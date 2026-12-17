"""Clips of a word: lines said by TTS voices, kept if Whisper hears them say their phrase.

Each TTS runs in its own environment and writes WAV files; clips and what Whisper heard are
cached, so a run that stops picks up where it was.
"""

import hashlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from importlib.resources import as_file, files
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf
import soxr

from .corpora import SAMPLE_RATE
from .designs import designs
from .hearing import Span, Transcribe, Word, find, hear, normal
from .sources import CACHE, source
from .spelling import bare, latin
from .texts import Kind, Line, lines, pool
from .voices import Silero

logger = logging.getLogger(__name__)

DESIGNS = 300
"""Training voices designed for Qwen3-TTS: docs/architecture/wakeword.md#voices."""
RETRIES = 3
"""Runs of a TTS in a row that make nothing before giving up."""
STARTING = 60 * 60
"""Seconds a TTS run may take to its first clip: a first run makes its environment and
downloads its model."""
STALLED = 5 * 60
"""Seconds between clips before a run counts as hung: Metal hangs at times."""
POLL = 10
SILERO_SHARE = 0.15
"""Silero's share of training clips: 29 voices, but each says the word with its exact stress."""
CLONED_FROM = 1.5
"""Seconds: the shortest clip a voice is cloned from."""


@dataclass(frozen=True)
class Job:
    id: str
    kind: Kind
    text: str
    """As the model reads it: only Silero takes stress marks."""
    phrase: str
    voice: str
    """A description, a Silero speaker, or the clip a voice is cloned from."""
    language: str


@dataclass(frozen=True)
class Clip:
    model: str
    job: Job
    audio: np.ndarray
    """At `SAMPLE_RATE`, float32."""
    span: Span
    """Where the phrase is: the word, a confusable, or a whole command."""


class Model(Protocol):
    name: str

    def say(self, jobs: Sequence[Job], out: Path) -> None:
        """`out/<id>.wav` for each job, skipping those there."""
        ...


class Script:
    """A TTS in its own environment: `tts/<name>.py`, run by uv with its pinned dependencies.

    `name` is its source's: a script named after its package would import itself.
    """

    def __init__(self, name: str) -> None:
        self.name, self._source = name, source(name)

    def say(self, jobs: Sequence[Job], out: Path) -> None:
        """Run until every clip is there: Metal sometimes kills or hangs a long run, and a rerun
        resumes."""
        uv = shutil.which("uv")
        if uv is None:
            raise RuntimeError("uv isn't on PATH: each TTS runs in an environment uv makes")
        failed = 0
        while todo := [j for j in jobs if not (out / f"{j.id}.wav").exists()]:
            out.mkdir(parents=True, exist_ok=True)
            listed = out / "jobs.jsonl"
            listed.write_text(
                "".join(json.dumps(asdict(j), ensure_ascii=False) + "\n" for j in todo)
            )
            logger.info("%s: %d clips", self.name, len(todo))
            with as_file(files(__package__).joinpath("tts", f"{self.name}.py")) as script:
                run = subprocess.Popen(  # noqa: S603 - our script, our arguments
                    [uv, "run", "--quiet", "--script", str(script), str(listed), str(out),
                     self._source.model, str(self._source.revision)],
                    start_new_session=True,  # a hung run is killed with the Python uv starts
                )  # fmt: skip
                code = watch(run, out)
            made = len(todo) - sum(not (out / f"{j.id}.wav").exists() for j in todo)
            failed = 0 if made else failed + 1
            if failed >= RETRIES:
                raise RuntimeError(f"{self.name} made nothing {RETRIES} times: {code}")
            if code:
                logger.warning("%s stopped (%d) after %d clips", self.name, code, made)


def watch(run: subprocess.Popen[bytes], out: Path) -> int:
    """`run`'s exit code, once it ends or hangs: no file in `out` for `STARTING` seconds, then
    for `STALLED`."""
    made, since, limit = _files(out), time.monotonic(), STARTING
    try:
        while run.poll() is None:
            time.sleep(POLL)
            if (now := _files(out)) != made:
                made, since, limit = now, time.monotonic(), STALLED
            elif time.monotonic() - since > limit:
                logger.warning("no clip in %d min: killing the run", limit // 60)
                break
    finally:
        if run.poll() is None:  # hung, or the tool was stopped: Ctrl-C doesn't reach its session
            os.killpg(run.pid, signal.SIGKILL)
    return run.wait()


def _files(out: Path) -> int:
    return sum(1 for _ in out.iterdir())


class SileroModel:
    name = "silero"

    def __init__(self) -> None:
        self._silero = Silero()
        self.speakers = self._silero.speakers

    def say(self, jobs: Sequence[Job], out: Path) -> None:
        todo = [j for j in jobs if not (out / f"{j.id}.wav").exists()]
        if not todo:
            return
        out.mkdir(parents=True, exist_ok=True)
        logger.info("silero: %d clips", len(todo))
        for job in todo:
            sf.write(out / f"{job.id}.wav", self._silero.say_as(job.text, job.voice), SAMPLE_RATE)


@dataclass(frozen=True)
class Order:
    """What one model says for a set: so many lines of each kind, in these voices."""

    model: Model
    voices: Sequence[str]
    positives: int
    confusables: int = 0
    speech: int = 0
    evals: bool = False
    stress: bool = False
    """The model reads `+` as stress."""
    english: bool = True


def plan(word: str, confusables: tuple[str, ...], order: Order, seed: int) -> list[Job]:
    after = pool(order.evals, order.english)
    said = [
        *lines("positive", (word,), order.positives, after, seed),
        *lines("confusable", confusables, order.confusables, after, seed + 1),
        *lines("speech", (), order.speech, after, seed + 2),
    ]
    rng = np.random.default_rng(seed + 3)
    jobs = {}
    for line in said:
        job = _job(line, order.voices[int(rng.integers(len(order.voices)))], order)
        jobs[job.id] = job
    return list(jobs.values())


def _job(line: Line, voice: str, order: Order) -> Job:
    text = line.text if order.stress else bare(line.text)
    key = hashlib.sha256(f"{order.model.name}|{voice}|{text}".encode()).hexdigest()[:16]
    return Job(key, line.kind, text, line.phrase, voice, line.language)


def training_orders(qwen: Model, silero: SileroModel, scale: float = 1.0) -> list[Order]:
    """Qwen3-TTS's designed voices and Silero's: 3,000 positives, 1,500 confusables, 150 commands
    alone, as livekit-wakeword makes."""

    def n(total: int, share: float) -> int:
        return max(1, round(total * scale * share))

    q, s = 1 - SILERO_SHARE, SILERO_SHARE
    return [
        Order(qwen, designs(DESIGNS, seed=0), n(3000, q), n(1500, q), n(150, q)),
        Order(
            silero, silero.speakers, n(3000, s), n(1500, s), n(150, s), stress=True, english=False
        ),
    ]


def eval_orders(voxcpm: Model, qwen: Model, scale: float = 1.0) -> list[Order]:
    """VoxCPM2's designed voices, and Qwen3-TTS's in descriptions training didn't use: those
    show what training learned of Qwen itself, not of the word."""

    def n(total: int) -> int:
        return max(1, round(total * scale))

    trained = frozenset(designs(DESIGNS, seed=0))
    return [
        Order(voxcpm, designs(100, seed=2), n(300), n(150), evals=True),
        Order(qwen, designs(40, seed=1, avoid=trained), n(200), evals=True),
    ]


def clone_orders(
    cosyvoice: Model, clips: Sequence[Clip], folder: str, scale: float = 1.0
) -> list[Order]:
    """CosyVoice3 cloning each VoxCPM2 voice from its longest clip in `folder`: a second
    decoder, with no timbre from training."""
    refs: dict[str, Clip] = {}
    for clip in clips:
        long = len(clip.audio) >= CLONED_FROM * SAMPLE_RATE
        if clip.model == "voxcpm2" and long:
            best = refs.get(clip.job.voice)
            refs[clip.job.voice] = (
                clip if best is None or len(clip.audio) > len(best.audio) else best
            )
    if not refs:
        return []
    out = CACHE / "clips" / folder / "voxcpm2"
    voices = [
        json.dumps({"wav": str(out / f"{c.job.id}.wav"), "text": c.job.text}, ensure_ascii=False)
        for c in refs.values()
    ]
    return [
        Order(cosyvoice, voices, max(1, round(300 * scale)), max(1, round(150 * scale)), evals=True)
    ]


def samples(clips: Sequence[Clip], out: Path, n: int = 20) -> Path:
    """`n` clips of each model and kind to listen to, named by what they say."""
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    rng = np.random.default_rng(0)
    groups: dict[tuple[str, str], list[Clip]] = {}
    for clip in clips:
        groups.setdefault((clip.model, clip.job.kind), []).append(clip)
    for (model, kind), group in groups.items():
        for i in rng.permutation(len(group))[:n]:
            clip = group[i]
            name = re.sub(r"[^\w,]+", "_", bare(clip.job.text)).strip("_")[:60]
            sf.write(out / f"{model}-{kind}-{clip.job.id[:4]}-{name}.wav", clip.audio, SAMPLE_RATE)
    return out


def make(
    word: str,
    confusables: tuple[str, ...],
    orders: Sequence[Order],
    transcribe: Callable[[], Transcribe],
    folder: str,
) -> list[Clip]:
    """Each order said, heard and kept if it says its phrase. Cached in `CACHE/clips/<folder>`.

    `transcribe` makes Whisper, which loads only if some clip hasn't been heard yet.
    """
    wake = {normal(s) for s in (bare(word), *latin(word))}
    kept: list[Clip] = []
    ear: Transcribe | None = None
    for order in orders:
        out = CACHE / "clips" / folder / order.model.name
        seed = int(hashlib.sha256(f"{folder}/{order.model.name}".encode()).hexdigest()[:8], 16)
        jobs = plan(word, confusables, order, seed)
        order.model.say(jobs, out)
        audio = [_load(out / f"{j.id}.wav") for j in jobs]
        heard = _heard(out / "heard.json")
        missing = [i for i, j in enumerate(jobs) if j.id not in heard]
        if missing:
            ear = ear or transcribe()
            for i, packed in zip(missing, hear([audio[i] for i in missing], ear), strict=True):
                found = find(packed, audio[i], jobs[i].phrase, wake) is not None
                # Whisper sometimes stops early in a packed window
                heard[jobs[i].id] = packed if found else ear(audio[i])
            _save(out / "heard.json", heard)
        clips = [
            Clip(order.model.name, j, a, span)
            for j, a in zip(jobs, audio, strict=True)
            if (span := find(heard[j.id], a, j.phrase, wake)) is not None
        ]
        logger.info(
            "%s: kept %d of %d clips; Whisper didn't hear the rest say theirs",
            order.model.name,
            len(clips),
            len(jobs),
        )
        kept += clips
    return kept


def _load(path: Path) -> np.ndarray:
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    mono: np.ndarray = audio.mean(axis=1)
    if rate != SAMPLE_RATE:
        mono = soxr.resample(mono, rate, SAMPLE_RATE)
    return mono.astype(np.float32)


def _heard(path: Path) -> dict[str, list[Word]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {k: [Word(*w) for w in words] for k, words in raw.items()}


def _save(path: Path, heard: dict[str, list[Word]]) -> None:
    raw = {k: [[w.text, w.start, w.end] for w in words] for k, words in heard.items()}
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
