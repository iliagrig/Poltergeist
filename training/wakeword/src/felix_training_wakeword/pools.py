"""Calibration audio: speech and noise from `sources.toml`, rooms simulated. Cached once built."""

import fnmatch
import io
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pyroomacoustics as pra
import soundfile as sf
import soxr
from huggingface_hub import HfApi, constants, hf_hub_download

from .sources import CACHE, Source, source

logger = logging.getLogger(__name__)

# Xet downloads stall at 0 bytes on some networks; plain HTTP is slower but finishes.
constants.HF_HUB_DISABLE_XET = True

SAMPLE_RATE = 16000
ROW = 60 * SAMPLE_RATE
"""Calibration audio comes in rows of a minute."""
SPEECH = (
    ("fleurs", "parquet-data/ru_ru/validation-00000-of-00001.parquet", 40),
    ("common_voice", "ru/validation-00000-of-00008.parquet", 40),
    ("fleurs", "parquet-data/en_us/validation-00000-of-00001.parquet", 40),
)
"""Source, file, minutes: two hours, as livekit-wakeword calibrates on, mostly Russian."""
NOISE_EVERY = 5
"""Every fifth MUSAN noise file: about an hour."""
ROOMS = 300
SILENT = 1e-5
"""RMS below which a noise file is silence."""


@dataclass(frozen=True)
class Pools:
    speech: np.ndarray
    """(minutes, ROW) int16."""
    noise: np.ndarray
    """Files concatenated, each at RMS 0.1, float16: what livekit-wakeword's `GpuNoise` samples."""
    rooms: np.ndarray
    """(n, SAMPLE_RATE) float32 impulse responses: direct path first, unit energy."""


def load(cache: Path = CACHE / "pools") -> Pools:
    return Pools(
        speech=_cached(cache / "speech.npy", _speech),
        noise=_cached(cache / "noise.npy", _noise),
        rooms=_cached(cache / "rooms.npy", lambda: simulate_rooms(ROOMS)),
    )


def _cached(path: Path, build: Callable[[], np.ndarray]) -> np.ndarray:
    if path.exists():
        cached: np.ndarray = np.load(path)
        return cached
    array = build()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, array)
    return array


def _speech() -> np.ndarray:
    rows = []
    for name, file, minutes in SPEECH:
        src = source(name)
        logger.info("calibration speech: %d min of %s %s", minutes, src.what, file)
        need = minutes * ROW
        audio = np.concatenate(list(_take(_utterances(src, file), need)))[:need]
        if len(audio) < need:
            raise ValueError(f"{file} holds less than {minutes} min of speech")
        rows.append(audio.reshape(minutes, ROW))
    speech: np.ndarray = (np.concatenate(rows) * 32767).astype(np.int16)
    return speech


def _take(chunks: Iterator[np.ndarray], samples: int) -> Iterator[np.ndarray]:
    total = 0
    for chunk in chunks:
        yield chunk
        total += len(chunk)
        if total >= samples:
            return


def _utterances(src: Source, file: str) -> Iterator[np.ndarray]:
    path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
    for batch in pq.ParquetFile(path).iter_batches(batch_size=64, columns=["audio"]):
        for row in batch.column("audio").to_pylist():
            yield _decode(row["bytes"])


def _decode(data: bytes) -> np.ndarray:
    audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    mono: np.ndarray = audio.mean(axis=1)
    if rate != SAMPLE_RATE:
        mono = soxr.resample(mono, rate, SAMPLE_RATE)
    return mono.astype(np.float32)


def _noise() -> np.ndarray:
    src = source("musan_noise")
    names = HfApi().list_repo_files(src.repo, repo_type="dataset", revision=src.revision)
    picked = sorted(fnmatch.filter(names, "noise/*/*.wav"))[::NOISE_EVERY]
    logger.info("calibration noise: %d files of %s", len(picked), src.what)
    parts = []
    for name in picked:
        path = hf_hub_download(src.repo, name, repo_type="dataset", revision=src.revision)
        audio = _decode(Path(path).read_bytes())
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
