"""Eval audio, apart from training's and calibration's: docs/architecture/wakeword.md#data.

Speech, noise and music in rows of a minute, and real rooms. Built once, then cached.
"""

import io
import json
import logging
import re
import tarfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import soxr
from huggingface_hub import hf_hub_download

from .evals import EvalPools
from .pools import ROW, SAMPLE_RATE, SILENT
from .sources import CACHE, download, source

logger = logging.getLogger(__name__)

EVAL_CACHE = CACHE.parent / "evals" / "wakeword"
WAKE = re.compile(r"фелик|felix|feliks", re.IGNORECASE)
"""Utterances naming the word in any form are not negatives."""


@dataclass(frozen=True)
class Part:
    source: str
    files: tuple[str, ...]
    minutes: int
    text: str = ""
    """The transcript column, for speech."""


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
    speech = _cached(cache / "speech.npy", lambda: _rows(_speech()))
    noise = _cached(cache / "noise.npy", lambda: _rows([_noise_rows(), _music_rows()]))
    return EvalPools(
        negatives=np.concatenate([speech, noise]),
        speech_rows=len(speech),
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


def _rows(streams: list[Iterator[np.ndarray]]) -> np.ndarray:
    """Each stream's audio cut into minutes, int16: 53 hours in float32 would take 12 GB."""
    rows = []
    for stream in streams:
        audio = np.concatenate([(c * 32767).clip(-32768, 32767).astype(np.int16) for c in stream])
        rows.append(audio[: len(audio) // ROW * ROW].reshape(-1, ROW))
    return np.concatenate(rows)


def _speech() -> list[Iterator[np.ndarray]]:
    return [_take(_utterances(part), part.minutes, part.source) for part in SPEECH]


def _utterances(part: Part) -> Iterator[np.ndarray]:
    src = source(part.source)
    drop = _ruls_dropped() if part.source == "ruls" else set()
    for file in part.files:
        path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
        columns = ["audio", part.text, *(["audio_filepath"] if drop else [])]
        for batch in pq.ParquetFile(path).iter_batches(batch_size=64, columns=columns):
            for row in batch.to_pylist():
                if WAKE.search(row[part.text]) or _book(row.get("audio_filepath", "")) in drop:
                    continue
                yield _decode(row["audio"]["bytes"])


def _take(chunks: Iterator[np.ndarray], minutes: int, what: str) -> Iterator[np.ndarray]:
    need, total = minutes * ROW, 0
    for chunk in chunks:
        yield chunk
        total += len(chunk)
        if total >= need:
            return
    logger.warning("%s: %.0f of %d minutes", what, total / ROW, minutes)


RULS_DROPPED = ("Ледяной поход",)
"""Public domain in the USA, but its author died in 1986: still under copyright in Russia."""


def _ruls_dropped() -> set[str]:
    src = source("ruls")
    books = Path(hf_hub_download(src.repo, "BOOKS.TXT", repo_type="dataset", revision=src.revision))
    return {
        line.split("|")[0].strip()
        for line in books.read_text(encoding="utf-8").splitlines()
        if any(title in line for title in RULS_DROPPED)
    }


def _book(audio_filepath: str) -> str:
    """RuLS paths run `…/<reader>/<book>/<file>`."""
    parts = Path(audio_filepath).parts
    return parts[-2] if len(parts) > 1 else ""


def _decode(data: bytes) -> np.ndarray:
    audio, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
    mono: np.ndarray = audio.mean(axis=1)
    if rate != SAMPLE_RATE:
        mono = soxr.resample(mono, rate, SAMPLE_RATE)
    return mono.astype(np.float32)


FSD50K_KEPT = (
    "http://creativecommons.org/publicdomain/zero/1.0/",
    "http://creativecommons.org/licenses/by/3.0/",
)
"""Clips under CC0 or CC BY; the rest of FSD50K is CC BY-NC or Sampling+."""


def _fsd50k(skip_minutes: int, minutes: int) -> Iterator[np.ndarray]:
    src, meta = source("fsd50k"), source("fsd50k_licenses")
    file = "metadata/eval_clips_info_FSD50K.json"
    path = hf_hub_download(meta.repo, file, repo_type="dataset", revision=meta.revision)
    info = json.loads(Path(path).read_text(encoding="utf-8"))
    kept = {name for name, clip in info.items() if clip["license"] in FSD50K_KEPT}
    skip, need, total = skip_minutes * ROW, minutes * ROW, 0
    for file in NOISE.files:
        path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=64, columns=["name", "audio"]):
            for row in batch.to_pylist():
                # named `eval_audio/<Freesound id>_0.ogg`
                if Path(row["name"]).stem.split("_")[0] not in kept:
                    continue
                audio = _decode(row["audio"])
                if skip > 0:
                    skip -= len(audio)
                    continue
                yield audio
                total += len(audio)
                if total >= need:
                    return


def _noise_rows() -> Iterator[np.ndarray]:
    return _fsd50k(0, NOISE.minutes)


FMA_KEPT = frozenset({0, 1, 2, 3, 4, 6, 9})
"""The repack's licenses that are CC BY, CC0 or public domain; it also holds Sampling+, Free Art
and the common-law recordings."""


def _music_rows() -> Iterator[np.ndarray]:
    src = source("fma")
    total, need = 0, MUSIC.minutes * ROW
    for file in MUSIC.files:
        path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=16, columns=["audio", "license"]):
            for row in batch.to_pylist():
                if row["license"] not in FMA_KEPT:
                    continue
                audio = _decode(row["audio"]["bytes"])[:ROW]  # a minute each: more artists
                yield audio
                total += len(audio)
                if total >= need:
                    return


def _mix() -> np.ndarray:
    """FSD50K after the noise rows, each clip at RMS 0.1, as livekit-wakeword's pools are."""
    parts = []
    for audio in _fsd50k(NOISE.minutes, MIX_MINUTES):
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
            response = _decode(file.read())
            peak = int(np.argmax(np.abs(response)))
            response = response[max(0, peak - 16) :][:SAMPLE_RATE]
            response = np.pad(response, (0, SAMPLE_RATE - len(response)))
            out.append(response / (np.sqrt(np.sum(response**2)) + 1e-8))
    logger.info("eval rooms: %d responses from %s", len(out), src.what)
    return np.stack(out).astype(np.float32)
