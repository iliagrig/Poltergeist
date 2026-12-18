"""Where a spoken phrase ends: on a pause, found by voice activity detection.

See docs/architecture/voice.md.
"""

import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Iterator, Sequence
from contextlib import contextmanager
from typing import Final

from felix_protocol import LONGEST_PHRASE, SAMPLE_RATE
from felix_sdk import VoiceActivityDetector

WAIT: Final = 5.0
"""Seconds without any speech that end a phrase: nothing was said."""
PRE_ROLL: Final = 0.3
"""Seconds of a follow-up's audio before its speech was heard: VAD hears a word's start late."""


class DetectionError(Exception):
    """The voice activity detector failed; the message says so."""


class Listener:
    def __init__(self, vad: VoiceActivityDetector | None, *, pause: float) -> None:
        self._vad = vad
        self._pause = pause

    @property
    def ends_on_pause(self) -> bool:
        """Else a phrase lasts as long as its recording."""
        return self._vad is not None

    def phrase(
        self,
        recording: AsyncIterable[bytes],
        *,
        before: Sequence[bytes] = (),
        speaking: bool = False,
    ) -> Phrase:
        """`before`: audio already recorded, such as the wake word; the pause counts after it.

        `speaking`: `before` holds speech, so the pause may come at once.
        """
        return Phrase(recording, self._vad, self._pause, before, speaking=speaking)

    async def speech(
        self, recording: AsyncIterable[bytes], *, within: float
    ) -> tuple[bytes, ...] | None:
        """The audio from `PRE_ROLL` before speech up to where it was heard, if it starts within
        `within` seconds; else, or without VAD, None."""
        if self._vad is None:
            return None
        with _detecting():
            speech = self._vad.listen()
        room = int(PRE_ROLL * SAMPLE_RATE) * 2
        earlier = b""
        waited = 0  # samples
        async for chunk in recording:
            with _detecting():
                if speech(chunk):
                    return (earlier, chunk) if earlier else (chunk,)
            earlier = (earlier + chunk)[-room:]
            waited += len(chunk) // 2
            if waited >= within * SAMPLE_RATE:
                return None
        return None


class Phrase:
    """A recording up to the pause that ends it."""

    def __init__(
        self,
        recording: AsyncIterable[bytes],
        vad: VoiceActivityDetector | None,
        pause: float,
        before: Sequence[bytes] = (),
        *,
        speaking: bool = False,
    ) -> None:
        self._recording = recording
        self._vad = vad
        self._pause = pause
        self._before = before
        self._speaking = speaking
        self._recorded = False
        self._sounded = False
        self.ended = asyncio.Event()

    @property
    def silent(self) -> bool:
        """Every sample was zero: no microphone sounds like that, a blocked one does."""
        return self._recorded and not self._sounded

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._before:
            yield self._noted(chunk)
        audio: AsyncIterator[bytes] = (self._noted(chunk) async for chunk in self._recording)
        if self._vad:
            longest = LONGEST_PHRASE - sum(map(len, self._before)) / 2 / SAMPLE_RATE
            audio = until_pause(
                audio, self._vad, self._pause, longest=longest, heard=self._speaking
            )
        async for chunk in audio:
            yield chunk
        self.ended.set()

    def _noted(self, chunk: bytes) -> bytes:
        self._recorded = True
        self._sounded = self._sounded or bool(chunk.strip(b"\0"))
        return chunk


async def until_pause(
    audio: AsyncIterable[bytes],
    vad: VoiceActivityDetector,
    pause: float,
    *,
    longest: float = LONGEST_PHRASE,
    heard: bool = False,
) -> AsyncIterator[bytes]:
    """`audio` up to `pause` without speech after speech, `WAIT` without any, or `longest`.

    `heard`: speech came before `audio`.
    """
    with _detecting():
        speech = vad.listen()
    quiet = total = 0  # samples: seconds would add up rounding errors
    async for chunk in audio:
        yield chunk
        with _detecting():
            speaking = speech(chunk)
        samples = len(chunk) // 2
        heard = heard or speaking
        quiet = 0 if speaking else quiet + samples
        total += samples
        if heard and quiet >= pause * SAMPLE_RATE:
            return
        if total >= (longest if heard else WAIT) * SAMPLE_RATE:
            return


@contextmanager
def _detecting() -> Iterator[None]:
    try:
        yield
    except Exception as error:
        raise DetectionError(f"voice activity detection failed: {error}") from error
