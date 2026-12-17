"""Calibration audio: speech, sounds and noise from `sources.toml`, rooms simulated. Cached once
built: docs/architecture/wakeword.md#bake."""

import fnmatch
import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyroomacoustics as pra
from huggingface_hub import HfApi, constants, hf_hub_download

from .corpora import SAMPLE_RATE, SILENT, Part, decode, fsd50k, music, rows, speech
from .sources import CACHE, source

logger = logging.getLogger(__name__)

# Xet downloads stall at 0 bytes on some networks; plain HTTP is slower but finishes.
constants.HF_HUB_DISABLE_XET = True

SPEECH = (
    Part("fleurs", ("parquet-data/ru_ru/validation-00000-of-00001.parquet",), 40, "transcription"),
    Part("common_voice", ("ru/validation-00000-of-00008.parquet",), 40, "sentence"),
    Part("fleurs", ("parquet-data/en_us/validation-00000-of-00001.parquet",), 40, "transcription"),
    Part("ruls", ("data/train-00004-of-00024.parquet",), 120, "text"),
    Part("sova_rudevices", ("data/train-00000-of-00019-919da34ee7bcc95c.parquet",), 120,
         "transcription"),
    Part("librispeech", ("all/train.clean.100/0000.parquet",), 120, "text"),
)  # fmt: skip
"""8 hours, two thirds Russian: what livekit-wakeword calibrates on, then other files of the
eval sets, so a threshold holds on speech like theirs."""
SOUNDS = Part("fsd50k", ("data/dev-000-000000.parquet", "data/dev-000-000001.parquet"), 60)
MUSIC = Part("fma", ("data/train-00001-of-00013.parquet",), 60)
"""Sounds and music from other files of the eval sets."""
NOISE_EVERY = 5
"""Every fifth MUSAN noise file: about an hour."""
ROOMS = 300


@dataclass(frozen=True)
class Pools:
    speech: np.ndarray
    """(minutes, ROW) int16."""
    sounds: np.ndarray
    """(minutes, ROW) int16: sounds and music, played through rooms and noise as speech is."""
    noise: np.ndarray
    """Files concatenated, each at RMS 0.1, float16: what livekit-wakeword's `GpuNoise` samples."""
    rooms: np.ndarray
    """(n, SAMPLE_RATE) float32 impulse responses: direct path first, unit energy."""


def load(cache: Path = CACHE / "pools") -> Pools:
    return Pools(
        speech=_cached(_named(cache, "speech", SPEECH), lambda: rows([speech(p) for p in SPEECH])),
        sounds=_cached(
            _named(cache, "sounds", (SOUNDS, MUSIC)), lambda: rows([fsd50k(SOUNDS), music(MUSIC)])
        ),
        noise=_cached(cache / "noise.npy", _noise),
        rooms=_cached(cache / "rooms.npy", lambda: simulate_rooms(ROOMS)),
    )


def _named(cache: Path, what: str, parts: tuple[Part, ...]) -> Path:
    """A file named after its parts, so changing them rebuilds it."""
    return cache / f"{what}-{hashlib.sha256(repr(parts).encode()).hexdigest()[:8]}.npy"


def _cached(path: Path, build: Callable[[], np.ndarray]) -> np.ndarray:
    if path.exists():
        cached: np.ndarray = np.load(path)
        return cached
    array = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, array)
    return array


def _noise() -> np.ndarray:
    src = source("musan_noise")
    names = HfApi().list_repo_files(src.repo, repo_type="dataset", revision=src.revision)
    picked = sorted(fnmatch.filter(names, "noise/*/*.wav"))[::NOISE_EVERY]
    logger.info("calibration noise: %d files of %s", len(picked), src.what)
    parts = []
    for name in picked:
        path = hf_hub_download(src.repo, name, repo_type="dataset", revision=src.revision)
        audio = decode(Path(path).read_bytes())
        rms = float(np.sqrt(np.mean(audio**2)))
        if rms > SILENT:
            parts.append((audio / rms * 0.1).astype(np.float16))
    return np.concatenate(parts)


def simulate_rooms(n: int, seed: int = 0) -> np.ndarray:
    """Shoebox rooms from a bathroom to a living room, reverberating for 0.2 to 0.8 s."""
    rng = np.random.default_rng(seed)
    out = np.zeros((n, SAMPLE_RATE), np.float32)
    for i in range(n):
        size = rng.uniform((2.5, 2.0, 2.4), (8.0, 6.0, 3.2))
        absorption, order = pra.inverse_sabine(rng.uniform(0.2, 0.8), size)
        room = pra.ShoeBox(
            size, fs=SAMPLE_RATE, materials=pra.Material(absorption), max_order=min(order, 30)
        )
        room.add_source(rng.uniform(0.3, size - 0.3))
        room.add_microphone(rng.uniform(0.3, size - 0.3))
        room.compute_rir()
        response = np.asarray(room.rir[0][0], np.float32)
        peak = int(np.argmax(np.abs(response)))
        response = response[max(0, peak - 16) :][:SAMPLE_RATE]
        out[i, : len(response)] = response / (np.sqrt(np.sum(response**2)) + 1e-8)
    return out
