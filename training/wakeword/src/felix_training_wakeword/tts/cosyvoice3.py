# /// script
# requires-python = "==3.10.*"
# dependencies = [
#     "torch==2.8.0",
#     "torchaudio==2.8.0",           # 2.9 drops the soundfile backend CosyVoice loads with
#     "numpy==1.26.4",
#     "onnxruntime==1.18.0",
#     "transformers==4.51.3",
#     "huggingface_hub==0.36.0",
#     "x-transformers==2.11.24",
#     "conformer==0.3.2",
#     "diffusers==0.29.0",
#     "HyperPyYAML==1.2.3",
#     "omegaconf==2.3.0",
#     "inflect==7.3.1",
#     "librosa==0.10.2",
#     "openai-whisper==20231117",
#     "modelscope==1.20.0",
#     "pyarrow==18.1.0",
#     "pyworld==0.3.4",              # for training, but the model config imports it
#     "setuptools==80.9.0",          # pyworld imports pkg_resources (removed in setuptools 81)
#     "soundfile==0.12.1",
#     "einops==0.8.1",
#     "matplotlib==3.7.5",           # imported by matcha.hifigan.xutils
# ]
# [tool.uv]
# build-constraint-dependencies = ["setuptools<81"]  # openai-whisper builds with pkg_resources
# ///
# ruff: noqa: S603, S607 - git, on our arguments
"""CosyVoice3: each job's text in the voice of a clip it clones, so evals get a second decoder.

Its own environment: CosyVoice isn't on PyPI and wants Python 3.10. `uv run --script
cosyvoice3.py JOBS OUT MODEL REVISION`, JOBS in JSON lines: {"id", "text", "voice"}, the voice
JSON: {"wav", "text"}, the clip to clone and what it says. Writes `OUT/<id>.wav`, skipping those
there. The first run checks out CosyVoice's code into the cache.
"""

import json
import logging
import os
import subprocess
import sys
import time
import types
import warnings
from pathlib import Path

os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*(pkg_resources|torchcodec).*")

CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "felix" / "wakeword"
REPO_URL = "https://github.com/FunAudioLLM/CosyVoice"
REPO_COMMIT = "06becc8476ae40d1cb9afe8143e7311e650a301c"
REPO_DIR = CACHE / "cosyvoice"
MODEL_FILES = [
    "CosyVoice-BlankEN/*", "campplus.onnx", "cosyvoice3.yaml", "flow.pt", "hift.pt", "llm.pt",
    "speech_tokenizer_v3.onnx", "README.md",
]  # fmt: skip
"""What zero-shot inference reads: not the TensorRT files, the batch tokenizer or llm.rl.pt."""
PROMPT_PREFIX = "You are a helpful assistant.<|endofprompt|>"
"""CosyVoice3 asserts `<|endofprompt|>` in the prompt: the official example's system line."""
TOO_SHORT = "Kernel size can't be greater than actual input size"
"""The vocoder's error when the model says a line in a few frames: «Феликс!» at times."""

logger = logging.getLogger("cosyvoice3")


def ensure_repo() -> None:
    """CosyVoice's code at a pinned commit: it isn't on PyPI."""
    git = ["git", "-C", str(REPO_DIR)]
    if not (REPO_DIR / ".git").exists():
        REPO_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "--quiet", str(REPO_DIR)], check=True)
        subprocess.run([*git, "remote", "add", "origin", REPO_URL], check=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    if head.stdout.strip() != REPO_COMMIT:
        subprocess.run(
            [*git, "fetch", "--quiet", "--depth", "1", "origin", REPO_COMMIT], check=True
        )
        subprocess.run([*git, "checkout", "--quiet", REPO_COMMIT], check=True)
    subprocess.run([*git, "submodule", "update", "--init", "--depth", "1", "--quiet"], check=True)


def import_cosyvoice() -> type:
    sys.path[:0] = [str(REPO_DIR), str(REPO_DIR / "third_party" / "Matcha-TTS")]
    # matcha.utils drags in lightning, hydra and rich, for training: an empty package instead
    matcha_utils = types.ModuleType("matcha.utils")
    matcha_utils.__path__ = [str(REPO_DIR / "third_party" / "Matcha-TTS" / "matcha" / "utils")]
    pylogger = types.ModuleType("matcha.utils.pylogger")
    pylogger.get_pylogger = logging.getLogger  # type: ignore[attr-defined]
    matcha_utils.pylogger = pylogger  # type: ignore[attr-defined]
    sys.modules["matcha.utils"] = matcha_utils
    sys.modules["matcha.utils.pylogger"] = pylogger
    import matcha  # noqa: PLC0415
    import matcha.utils.audio  # noqa: PLC0415

    matcha.utils = matcha_utils  # hyperpyyaml looks names up by attribute
    from cosyvoice.cli.cosyvoice import CosyVoice3  # noqa: PLC0415

    return CosyVoice3


def load(model_dir: str):
    import torch  # noqa: PLC0415

    cosyvoice3 = import_cosyvoice()
    sys.modules["cosyvoice.cli.cosyvoice"].tqdm = lambda it, **_: it  # no bar per sentence
    model = cosyvoice3(model_dir)  # CUDA or CPU only: moved to the Apple GPU below
    logging.getLogger().setLevel(logging.WARNING)  # the repo sets the root logger to DEBUG
    logger.setLevel(logging.INFO)
    if torch.backends.mps.is_available():
        device = torch.device("mps")
        model.model.llm.to(device)
        model.model.flow.to(device)
        model.model.device = model.frontend.device = device
        # the vocoder's pitch predictor runs in float64, which MPS lacks
        vocode = model.model.hift.inference
        model.model.hift.inference = lambda speech_feat, **kw: vocode(
            speech_feat=speech_feat.cpu(), **kw
        )
        # top-p sampling loops over the logits in Python: one copy per token beats 25 syncs
        sample = model.model.llm.sampling
        model.model.llm.sampling = lambda scores, decoded, k: sample(scores.cpu(), decoded, k)
    return model


def main(jobs_path: Path, out: Path, model_id: str, revision: str) -> None:
    jobs = [json.loads(line) for line in jobs_path.read_text(encoding="utf-8").splitlines()]
    todo = [j for j in jobs if not (out / f"{j['id']}.wav").exists()]
    if not todo:
        return
    out.mkdir(parents=True, exist_ok=True)
    ensure_repo()
    import numpy as np  # noqa: PLC0415
    import soundfile as sf  # noqa: PLC0415
    import torch  # noqa: PLC0415
    from huggingface_hub import snapshot_download  # noqa: PLC0415

    model = load(snapshot_download(model_id, revision=revision, allow_patterns=MODEL_FILES))
    speakers: dict[str, str] = {}
    started, seconds = time.monotonic(), 0.0
    for done, job in enumerate(todo, 1):
        if job["voice"] not in speakers:
            ref = json.loads(job["voice"])
            speakers[job["voice"]] = f"spk{len(speakers)}"
            model.add_zero_shot_spk(PROMPT_PREFIX + ref["text"], ref["wav"], speakers[job["voice"]])
        try:
            with torch.inference_mode():
                # its text normalizer knows only Chinese and English
                chunks = [
                    o["tts_speech"]
                    for o in model.inference_zero_shot(
                        job["text"], "", "", zero_shot_spk_id=speakers[job["voice"]],
                        stream=False, text_frontend=False,
                    )
                ]  # fmt: skip
            wav = torch.cat(chunks, dim=1).squeeze(0).numpy()
        except RuntimeError as error:
            if TOO_SHORT not in str(error):
                raise
            # silence: Whisper hears nothing in it, so the clip is dropped, and a rerun skips it
            logger.warning("cosyvoice3: %r came out too short: silence instead", job["text"])
            wav = np.zeros(model.sample_rate // 2, np.float32)
        partial = out / f"{job['id']}.partial.wav"
        sf.write(partial, wav, model.sample_rate)
        partial.replace(out / f"{job['id']}.wav")
        seconds += len(wav) / model.sample_rate
        if done % 20 == 0 or done == len(todo):
            took = time.monotonic() - started
            logger.info("cosyvoice3: %d/%d clips, %.1fx real time", done, len(todo), seconds / took)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
