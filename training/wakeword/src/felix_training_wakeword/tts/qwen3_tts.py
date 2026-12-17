# /// script
# requires-python = "==3.12.*"
# dependencies = ["qwen-tts==0.1.1", "soundfile>=0.12", "huggingface-hub>=0.30"]
# ///
"""Qwen3-TTS VoiceDesign: each job's text in the voice its description designs.

Its own environment: qwen-tts pins transformers.
`uv run --script qwen3_tts.py JOBS OUT MODEL REVISION`, JOBS in JSON lines:
{"id", "text", "voice", "language"}. Writes `OUT/<id>.wav`, skipping those there.
"""

import json
import logging
import sys
import time
from pathlib import Path

import soundfile as sf
import torch
from huggingface_hub import snapshot_download
from qwen_tts import Qwen3TTSModel

BATCH = 16
MAX_TOKENS = 240
"""20 s at 12 codes a second: a sample that rambles on would hold up its whole batch."""
LANGUAGES = {"ru": "russian", "en": "auto"}
"""A line that runs into English mixes both: the model picks per word."""

logger = logging.getLogger("qwen")


def main(jobs_path: Path, out: Path, model_id: str, revision: str) -> None:
    jobs = [json.loads(line) for line in jobs_path.read_text(encoding="utf-8").splitlines()]
    todo = sorted(
        (j for j in jobs if not (out / f"{j['id']}.wav").exists()), key=lambda j: len(j["text"])
    )
    if not todo:
        return
    out.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "mps"
    model = Qwen3TTSModel.from_pretrained(
        snapshot_download(model_id, revision=revision),
        device_map=device,
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    started, done, seconds = time.monotonic(), 0, 0.0
    for k in range(0, len(todo), BATCH):
        batch = todo[k : k + BATCH]
        wavs, rate = model.generate_voice_design(
            text=[j["text"] for j in batch],
            instruct=[j["voice"] for j in batch],
            language=[LANGUAGES[j["language"]] for j in batch],
            max_new_tokens=MAX_TOKENS,
        )
        for job, wav in zip(batch, wavs, strict=True):
            partial = out / f"{job['id']}.partial.wav"
            sf.write(partial, wav, rate)
            partial.replace(out / f"{job['id']}.wav")
            seconds += len(wav) / rate
        done += len(batch)
        took = time.monotonic() - started
        logger.info("qwen: %d/%d clips, %.1fx real time", done, len(todo), seconds / took)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    main(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
