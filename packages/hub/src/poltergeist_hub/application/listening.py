"""Where a spoken phrase ends: on a pause, found by voice activity detection.

See docs/architecture/voice.md.
"""

from collections.abc import AsyncIterable, AsyncIterator
from typing import Final

from poltergeist_hub.application.voice import stage
from poltergeist_sdk import SAMPLE_RATE, VoiceActivityDetector

WAIT: Final = 5.0
"""Seconds without any speech that end a phrase: nothing was said."""
LONGEST: Final = 15.0
"""Seconds that end any phrase: noise that never pauses mustn't stream to the cloud forever."""


class Listener:
    def __init__(self, vad: VoiceActivityDetector | None, *, pause: float) -> None:
        self._vad = vad
        self._pause = pause

    @property
    def ends_on_pause(self) -> bool:
        """Else a phrase lasts as long as its recording."""
        return self._vad is not None

    def phrase(self, recording: AsyncIterable[bytes]) -> Phrase:
        return Phrase(recording, self._vad, self._pause)


class Phrase:
    """A recording up to the pause that ends it."""

    def __init__(
        self, recording: AsyncIterable[bytes], vad: VoiceActivityDetector | None, pause: float
    ) -> None:
        self._recording = recording
        self._vad = vad
        self._pause = pause
        self._recorded = False
        self._sounded = False

    @property
    def silent(self) -> bool:
        """Every sample was zero: no microphone sounds like that, a blocked one does."""
        return self._recorded and not self._sounded

    async def __aiter__(self) -> AsyncIterator[bytes]:
        audio = self._noted()
        async for chunk in until_pause(audio, self._vad, self._pause) if self._vad else audio:
            yield chunk

    async def _noted(self) -> AsyncIterator[bytes]:
        async for chunk in self._recording:
            self._recorded = True
            self._sounded = self._sounded or bool(chunk.strip(b"\0"))
            yield chunk


async def until_pause(
    audio: AsyncIterable[bytes], vad: VoiceActivityDetector, pause: float
) -> AsyncIterator[bytes]:
    """`audio` up to `pause` without speech after speech, `WAIT` without any, or `LONGEST`."""
    with stage("voice activity detection"):
        speech = vad.listen()
    heard = False
    quiet = total = 0  # samples: seconds would add up rounding errors
    async for chunk in audio:
        yield chunk
        with stage("voice activity detection"):
            speaking = speech(chunk)
        samples = len(chunk) // 2
        heard = heard or speaking
        quiet = 0 if speaking else quiet + samples
        total += samples
        if heard and quiet >= pause * SAMPLE_RATE:
            return
        if total >= (LONGEST if heard else WAIT) * SAMPLE_RATE:
            return
