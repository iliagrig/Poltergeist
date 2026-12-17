"""Eval audio, apart from training's and calibration's: docs/architecture/wakeword.md#data.

Speech, noise and music in rows of a minute, and real rooms. Built once, then cached.
"""

import logging
import tarfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import numpy as np

from .corpora import SAMPLE_RATE, SILENT, Part, decode, fsd50k, music, rows, speech
from .evals import EvalPools
from .sources import CACHE, download, source

logger = logging.getLogger(__name__)

EVAL_CACHE = CACHE.parent / "evals" / "wakeword"


SPEECH = (
    Part(
        "librispeech",
        tuple(
            f"all/{split}/0000.parquet"
            for split in ("test.clean", "test.other", "validation.clean", "validation.other")
        ),
        1260,
        "text",
    ),
    Part(
        "sova_rudevices",
        (
            "data/test-00000-of-00002-e3baf0fee2116c5f.parquet",
            "data/test-00001-of-00002-70b0ab0d98d48e85.parquet",
            "data/validation-00000-of-00002-9eda014291c37b1d.parquet",
            "data/validation-00001-of-00002-422d296f93d4505d.parquet",
        ),
        700,
        "transcription",
    ),
    Part(
        "ruls",
        (
            "data/test-00000-of-00001.parquet",
            "data/validation-00000-of-00001.parquet",
            *(f"data/train-0000{i}-of-00024.parquet" for i in range(4)),
        ),
        1200,
        "text",
    ),
)  # fmt: skip
"""Source, files, minutes at most: about 53 hours, 60% Russian."""
NOISE = Part(
    "fsd50k", tuple(f"data/eval-00{i}-00000{j}.parquet" for i in range(4) for j in range(3)), 300
)
MUSIC = Part("fma", ("data/train-00000-of-00013.parquet",), 300)
MIX_MINUTES = 300
"""Of FSD50K beside the noise rows: what's mixed into the rest."""


def load(cache: Path = EVAL_CACHE) -> EvalPools:
    said = _cached(cache / "speech.npy", lambda: rows([speech(part) for part in SPEECH]))
    noise = _cached(cache / "noise.npy", lambda: rows([fsd50k(NOISE), music(MUSIC)]))
    return EvalPools(
        negatives=np.concatenate([said, noise]),
        speech_rows=len(said),
        noise=_cached(cache / "mix.npy", _mix),
        rooms=_cached(cache / "rooms.npy", _rooms),
    )


def _cached(path: Path, build: Callable[[], np.ndarray]) -> np.ndarray:
    if path.exists():
        cached: np.ndarray = np.load(path, mmap_mode="r")
        return cached
    array = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, array)
    return array


def _mix() -> np.ndarray:
    """FSD50K after the noise rows, each clip at RMS 0.1, as livekit-wakeword's pools are."""
    parts = []
    for audio in fsd50k(replace(NOISE, minutes=MIX_MINUTES), skip_minutes=NOISE.minutes):
        rms = float(np.sqrt(np.mean(audio**2)))
        if rms > SILENT:
            parts.append((audio / rms * 0.1).astype(np.float16))
    return np.concatenate(parts)


def _rooms() -> np.ndarray:
    """BUT ReverbDB's measured responses: direct path first, a second long, unit energy."""
    src = source("but_reverbdb")
    archive = download(src, EVAL_CACHE / "but_reverbdb.tgz")
    out = []
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            if (
                not member.isfile()
                or "/RIR/" not in member.name
                or not member.name.endswith(".wav")
            ):
                continue
            file = tar.extractfile(member)
            if file is None:
                continue
            response = decode(file.read())
            peak = int(np.argmax(np.abs(response)))
            response = response[max(0, peak - 16) :][:SAMPLE_RATE]
            response = np.pad(response, (0, SAMPLE_RATE - len(response)))
            out.append(response / (np.sqrt(np.sum(response**2)) + 1e-8))
    logger.info("eval rooms: %d responses from %s", len(out), src.what)
    return np.stack(out).astype(np.float32)
