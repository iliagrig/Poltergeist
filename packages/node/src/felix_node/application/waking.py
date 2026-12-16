"""Between turns, the wake word detector hears the open mic.

See docs/architecture/wakeword.md#what-leaves-the-node.
"""

from collections import deque
from collections.abc import AsyncIterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final

from felix_protocol import SAMPLE_RATE, Wake
from felix_sdk import WakeWordDetector

KEEP: Final = 2.0
"""Seconds of audio in memory while waiting for the word: nothing older is kept."""


class WakeError(Exception):
    """The wake word detector failed; the message says so."""


@dataclass(frozen=True)
class Woken:
    wake: Wake
    before: tuple[bytes, ...]
    """The audio from the word's `pre_roll` before the detection up to it."""


class Waker:
    def __init__(self, detector: WakeWordDetector) -> None:
        self._detector = detector
        self._word = detector.word

    @property
    def word(self) -> str:
        """As the user reads it: Феликс."""
        return self._word.spellings[0].capitalize()

    async def wait(self, recording: AsyncIterable[bytes]) -> Woken:
        """Hears `recording` up to the word, starting afresh."""
        with _detecting():
            heard = self._detector.listen()
        room = _bytes(max(KEEP, self._word.pre_roll))
        kept = deque[bytes]()
        size = 0
        async for chunk in recording:
            kept.append(chunk)
            size += len(chunk)
            while size - len(kept[0]) >= room:
                size -= len(kept.popleft())
            with _detecting():
                woke = heard(chunk)
            if woke:
                wake = Wake(score=woke.score, sure=woke.sure, spellings=self._word.spellings)
                return Woken(wake, _last(kept, self._word.pre_roll))
        raise WakeError("the microphone stopped")


def _last(chunks: deque[bytes], seconds: float) -> tuple[bytes, ...]:
    room = _bytes(seconds)
    picked = []
    for chunk in reversed(chunks):
        if room <= 0:
            break
        picked.append(chunk[-room:])
        room -= len(chunk)
    return tuple(reversed(picked))


def _bytes(seconds: float) -> int:
    """Of 16-bit audio: whole samples."""
    return int(seconds * SAMPLE_RATE) * 2


@contextmanager
def _detecting() -> Iterator[None]:
    try:
        yield
    except Exception as error:
        raise WakeError(f"wake word detection failed: {error}") from error
