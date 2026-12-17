"""Speech, sounds and music from the datasets in `sources.toml`, in rows of a minute: what
calibration and evals play to a detector that isn't its word."""

import io
import json
import logging
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import soxr
from huggingface_hub import hf_hub_download

from .sources import source

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
ROW = 60 * SAMPLE_RATE
"""Negatives come in rows of a minute."""
SILENT = 1e-5
"""RMS below which a file is silence."""
WAKE = re.compile(r"фелик|felix|feliks", re.IGNORECASE)
"""Utterances naming the word in any form are not negatives."""


@dataclass(frozen=True)
class Part:
    source: str
    files: tuple[str, ...]
    minutes: int
    """At most."""
    text: str = ""
    """The transcript column, for speech."""


def rows(streams: Sequence[Iterator[np.ndarray]]) -> np.ndarray:
    """Each stream's audio cut into minutes, int16: 53 hours in float32 would take 12 GB."""
    out = []
    for stream in streams:
        audio = np.concatenate([(c * 32767).clip(-32768, 32767).astype(np.int16) for c in stream])
        out.append(audio[: len(audio) // ROW * ROW].reshape(-1, ROW))
    return np.concatenate(out)


def speech(part: Part) -> Iterator[np.ndarray]:
    """`part`'s utterances, but those that name the word."""
    return _take(_utterances(part), part.minutes, part.source)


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
                yield decode(row["audio"]["bytes"])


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


def decode(data: bytes) -> np.ndarray:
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


def fsd50k(part: Part, skip_minutes: int = 0) -> Iterator[np.ndarray]:
    """`part`'s FSD50K clips under CC0 or CC BY, after the first `skip_minutes` of them.

    Its files are shards of one split, `data/<split>-…`, whose clips' licenses are in
    `metadata/<split>_clips_info_FSD50K.json`.
    """
    src, meta = source("fsd50k"), source("fsd50k_licenses")
    split = Path(part.files[0]).name.split("-")[0]
    file = f"metadata/{split}_clips_info_FSD50K.json"
    path = hf_hub_download(meta.repo, file, repo_type="dataset", revision=meta.revision)
    info = json.loads(Path(path).read_text(encoding="utf-8"))
    kept = {name for name, clip in info.items() if clip["license"] in FSD50K_KEPT}
    skip, need, total = skip_minutes * ROW, part.minutes * ROW, 0
    for file in part.files:
        path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=64, columns=["name", "audio"]):
            for row in batch.to_pylist():
                # named `<split>_audio/<Freesound id>_0.ogg`
                if Path(row["name"]).stem.split("_")[0] not in kept:
                    continue
                audio = decode(row["audio"])
                if skip > 0:
                    skip -= len(audio)
                    continue
                yield audio
                total += len(audio)
                if total >= need:
                    return


FMA_KEPT = frozenset({0, 1, 2, 3, 4, 6, 9})
"""The repack's licenses that are CC BY, CC0 or public domain; it also holds Sampling+, Free Art
and the common-law recordings."""


def music(part: Part) -> Iterator[np.ndarray]:
    """A minute of each of `part`'s FMA tracks under CC BY, CC0 or public domain."""
    src = source("fma")
    total, need = 0, part.minutes * ROW
    for file in part.files:
        path = hf_hub_download(src.repo, file, repo_type="dataset", revision=src.revision)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=16, columns=["audio", "license"]):
            for row in batch.to_pylist():
                if row["license"] not in FMA_KEPT:
                    continue
                audio = decode(row["audio"]["bytes"])[:ROW]  # a minute each: more artists
                yield audio
                total += len(audio)
                if total >= need:
                    return
