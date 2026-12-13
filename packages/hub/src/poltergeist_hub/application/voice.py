"""A voice turn: hear a phrase, answer it, say the answer. See docs/architecture/voice.md."""

from collections.abc import AsyncIterable, AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Final, Protocol

from poltergeist_hub.application.assistant import Answer, Assistant
from poltergeist_protocol import Actor
from poltergeist_sdk import (
    SAMPLE_RATE,
    SpeechToText,
    TextToSpeech,
    Transcript,
    VoiceActivityDetector,
)

WAIT: Final = 5.0
"""Seconds without any speech that end a phrase: nothing was said."""
LONGEST: Final = 15.0
"""Seconds that end any phrase: noise that never pauses mustn't stream to the cloud forever."""


class Speaker(Protocol):
    async def play(self, audio: AsyncIterable[bytes], sample_rate: int) -> None:
        """Plays 16-bit mono PCM as it arrives, in whole samples; returns once it's heard."""
        ...


class VoiceError(Exception):
    """A stage of the turn failed; the message names it."""


class SilentMicrophoneError(VoiceError):
    """Every sample was zero: no microphone sounds like that, a blocked one does."""


class Voice:
    def __init__(  # noqa: PLR0913 - a port each, and the pause
        self,
        assistant: Assistant,
        stt: SpeechToText,
        tts: TextToSpeech,
        speaker: Speaker,
        vad: VoiceActivityDetector | None,
        *,
        pause: float,
    ) -> None:
        self._assistant = assistant
        self._stt = stt
        self._tts = tts
        self._speaker = speaker
        self._vad = vad
        self._pause = pause

    @property
    def ends_on_pause(self) -> bool:
        """Else a phrase lasts as long as its audio."""
        return self._vad is not None

    async def hear(self, audio: AsyncIterable[bytes]) -> Transcript:
        """The phrase in `audio`, in one of the languages Polter answers in.

        With a voice activity detector, it ends on a pause, before the audio does.
        """
        recording = _Recording(audio)
        phrase = until_pause(recording, self._vad, self._pause) if self._vad else recording
        with _stage("speech to text"):
            transcript = await self._stt.transcribe(phrase, self._assistant.languages)
        if recording.silent:
            raise SilentMicrophoneError("the microphone sent only silence")
        return transcript

    async def answer(self, transcript: Transcript, *, actor: Actor) -> Answer:
        return await self._assistant.answer(
            transcript.text, actor=actor, language=transcript.language
        )

    async def say(self, answer: Answer) -> None:
        audio = whole_samples(self._tts.synthesize(answer.text, answer.language))
        with _stage("text to speech"):
            await self._speaker.play(audio, self._tts.sample_rate)


@contextmanager
def _stage(name: str) -> Iterator[None]:
    """Names the stage that failed; a failure of an inner stage keeps its own name."""
    try:
        yield
    except VoiceError:
        raise
    except Exception as error:
        raise VoiceError(f"{name} failed: {error}") from error


class _Recording:
    """Passes the audio through, noting whether all of it was zeros."""

    def __init__(self, audio: AsyncIterable[bytes]) -> None:
        self._audio = audio
        self._recorded = False
        self._sounded = False

    @property
    def silent(self) -> bool:
        return self._recorded and not self._sounded

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._audio:
            self._recorded = True
            if not self._sounded and chunk.strip(b"\0"):
                self._sounded = True
            yield chunk


async def until_pause(
    audio: AsyncIterable[bytes], vad: VoiceActivityDetector, pause: float
) -> AsyncIterator[bytes]:
    """`audio` up to `pause` without speech after speech, `WAIT` without any, or `LONGEST`."""
    with _stage("voice activity detection"):
        speech = vad.listen()
    heard = False
    quiet = total = 0  # samples: seconds would add up rounding errors
    async for chunk in audio:
        yield chunk
        with _stage("voice activity detection"):
            speaking = speech(chunk)
        samples = len(chunk) // 2
        heard = heard or speaking
        quiet = 0 if speaking else quiet + samples
        total += samples
        if heard and quiet >= pause * SAMPLE_RATE:
            return
        if total >= (LONGEST if heard else WAIT) * SAMPLE_RATE:
            return


async def whole_samples(audio: AsyncIterable[bytes]) -> AsyncIterator[bytes]:
    """16-bit audio in chunks of whole samples: a network chunk can end mid-sample."""
    rest = b""
    async for chunk in audio:
        data = rest + chunk
        cut = len(data) - len(data) % 2
        rest = data[cut:]
        if cut:
            yield data[:cut]
