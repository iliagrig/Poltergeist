# /// script
# requires-python = "==3.12.*"
# dependencies = ["voxcpm==2.0.3", "soundfile>=0.12", "huggingface-hub>=0.30"]
# ///
"""VoxCPM2: each job's text in the voice its description designs.

Its own environment: voxcpm pulls gradio, funasr and modelscope.
`uv run --script voxcpm2.py JOBS OUT MODEL REVISION`, JOBS in JSON lines: {"id", "text", "voice"}.
Writes `OUT/<id>.wav`, skipping those there.
"""

import json
import logging
import sys
import time
from pathlib import Path

import soundfile as sf
import torch
from huggingface_hub import snapshot_download
from voxcpm import VoxCPM

logger = logging.getLogger("voxcpm")


def main(jobs_path: Path, out: Path, model_id: str, revision: str) -> None:
    jobs = [json.loads(line) for line in jobs_path.read_text(encoding="utf-8").splitlines()]
    todo = [j for j in jobs if not (out / f"{j['id']}.wav").exists()]
    if not todo:
        return
    out.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "mps"
    model = VoxCPM(
        snapshot_download(model_id, revision=revision),
        zipenhancer_model_path=None,
        enable_denoiser=False,
        optimize=False,
        device=device,
    )
    rate = model.tts_model.sample_rate
    started, seconds = time.monotonic(), 0.0
    for done, job in enumerate(todo, 1):
        # VoxCPM2 designs a voice from a description in parentheses before the text
        wav = model.generate(text=f"({job['voice']}){job['text']}")
        partial = out / f"{job['id']}.partial.wav"
        sf.write(partial, wav, rate)
        partial.replace(out / f"{job['id']}.wav")
        seconds += len(wav) / rate
        if done % 20 == 0 or done == len(todo):
            took = time.monotonic() - started
            logger.info("voxcpm: %d/%d clips, %.1fx real time", done, len(todo), seconds / took)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
