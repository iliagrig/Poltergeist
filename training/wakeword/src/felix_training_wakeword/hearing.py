# ruff: noqa: RUF001, RUF002 - Russian examples
"""Whether a clip says its phrase, and where the phrase ends: faster-whisper, then the audio."""

import logging
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import torch

from .corpora import SAMPLE_RATE
from .sources import source

logger = logging.getLogger(__name__)

WINDOW = 28.0
"""Seconds of clips packed into one of Whisper's 30 s windows: it costs the same as one clip."""
GAP = 1.0
"""Seconds of silence between packed clips, so Whisper keeps them apart."""
FRAME = SAMPLE_RATE // 100
QUIET = -35.0
"""dB below the clip's loudest frame: quieter frames are silence. TTS clips have no noise."""
CLOSURE = 0.12
"""Seconds of silence still inside a word: the stop before «с» in «Феликс» is about 0.08."""


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass(frozen=True)
class Span:
    start: float
    end: float


Transcribe = Callable[[np.ndarray], list[Word]]


class Ear:
    """faster-whisper `large-v3-turbo`, on the GPU where there is one."""

    def __init__(self) -> None:
        from faster_whisper import WhisperModel  # noqa: PLC0415 - a second to import
        from huggingface_hub import snapshot_download  # noqa: PLC0415

        src = source("faster_whisper")
        path = snapshot_download(src.model, revision=src.revision)
        device = (
            "cuda"
            if torch.cuda.is_available()
            else "mps"
            if torch.backends.mps.is_available()
            else "cpu"
        )
        self._model = WhisperModel(
            path,
            device=device,
            compute_type="int8" if device == "cpu" else "float16",
            cpu_threads=os.cpu_count() or 4,
        )

    def __call__(self, audio: np.ndarray) -> list[Word]:
        segments, _ = self._model.transcribe(
            audio,
            language="ru",
            word_timestamps=True,
            condition_on_previous_text=False,
            vad_filter=False,
        )
        return [Word(w.word.strip(), w.start, w.end) for s in segments for w in s.words or []]


def hear(clips: Sequence[np.ndarray], transcribe: Transcribe) -> list[list[Word]]:
    """Each clip's words, timed from its start. Clips are packed `WINDOW` seconds at a time."""
    heard: list[list[Word]] = [[] for _ in clips]
    gap = np.zeros(int(GAP * SAMPLE_RATE), np.float32)
    for batch in _packs(clips):
        starts = np.cumsum([0] + [len(clips[i]) + len(gap) for i in batch])[:-1] / SAMPLE_RATE
        audio = np.concatenate([part for i in batch for part in (clips[i], gap)])
        for word in transcribe(audio):
            middle = (word.start + word.end) / 2
            k = int(np.searchsorted(starts, middle, side="right")) - 1
            i = batch[max(k, 0)]
            offset = starts[max(k, 0)]
            if middle <= offset + len(clips[i]) / SAMPLE_RATE + GAP / 2:
                heard[i].append(Word(word.text, max(0.0, word.start - offset), word.end - offset))
    return heard


def _packs(clips: Sequence[np.ndarray]) -> list[list[int]]:
    packs: list[list[int]] = [[]]
    seconds = 0.0
    for i, clip in enumerate(clips):
        length = len(clip) / SAMPLE_RATE + GAP
        if packs[-1] and seconds + length > WINDOW:
            packs.append([])
            seconds = 0.0
        packs[-1].append(i)
        seconds += length
    return [p for p in packs if p]


def normal(text: str) -> str:
    return re.sub(r"[^\w]", "", text.lower().replace("ё", "е"))


def find(words: list[Word], audio: np.ndarray, phrase: str, wake: set[str]) -> Span | None:
    """Where a clip says `phrase`, or None if Whisper doesn't hear it.

    `wake`: the wake word's spellings. A positive's phrase is one of them; any other clip heard
    naming the wake word is dropped. An empty phrase: a command alone, the whole utterance.
    A confusable may be heard one letter off: «Филип» for «Филипп».
    """
    said = [normal(w.text) for w in words]
    named = [i for i, s in enumerate(said) if s in wake]
    if normal(phrase) in wake:
        return _span(words, audio, named[0]) if named else None
    if named or not words:
        return None
    if not phrase:
        return utterance(audio)
    target = normal(phrase)
    hits = [i for i, s in enumerate(said) if _one_off(s, target)]
    return _span(words, audio, hits[0]) if hits else None


def _one_off(a: str, b: str) -> bool:
    """Equal, or one letter added, dropped or changed."""
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return a[i + 1 :] == b[i + 1 :] or a[i:] == b[i + 1 :] or a[i + 1 :] == b[i:]


def _span(words: list[Word], audio: np.ndarray, i: int) -> Span:
    after = words[i + 1].start if i + 1 < len(words) else None
    return Span(words[i].start, word_end(audio, words[i].start, words[i].end, after))


def word_end(audio: np.ndarray, start: float, end: float, after: float | None) -> float:
    """Whisper's end of a word, moved to where its sound ends.

    Whisper cuts quiet endings: «Феликс» loses its «с» by 0.1 to 0.3 s. Inside speech, the end
    moves on to the next silence, or to the next word's start; in a pause, back to the sound.
    """
    segments = _speech(audio)
    for s, e in segments:
        if s <= end <= e:
            return max(end, min(e, after)) if after is not None else e
    before = [e for s, e in segments if start < e <= end]
    return before[-1] if before else end


def utterance(audio: np.ndarray) -> Span:
    segments = _speech(audio)
    return (
        Span(segments[0][0], segments[-1][1]) if segments else Span(0.0, len(audio) / SAMPLE_RATE)
    )


def _speech(audio: np.ndarray) -> list[tuple[float, float]]:
    """Stretches of sound in seconds, with silences shorter than `CLOSURE` bridged."""
    frames = audio[: len(audio) // FRAME * FRAME].reshape(-1, FRAME)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    if not len(rms) or rms.max() == 0:
        return []
    loud = np.flatnonzero(rms >= rms.max() * 10 ** (QUIET / 20))
    segments: list[list[int]] = []
    for f in loud:
        if segments and (f - segments[-1][1]) * FRAME / SAMPLE_RATE <= CLOSURE:
            segments[-1][1] = int(f) + 1
        else:
            segments.append([int(f), int(f) + 1])
    step = FRAME / SAMPLE_RATE
    return [(s * step, e * step) for s, e in segments]
