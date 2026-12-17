"""A voice turn: hear a phrase, answer it, speak the answer. See docs/architecture/voice.md."""

import re
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from typing import Final

from felix_hub.application.assistant import Answer, Assistant
from felix_protocol import Actor
from felix_sdk import SpeechToText, TextToSpeech, Transcript

# An abbreviation would end a sentence early, at worst splitting one TTS request in two.
SENTENCE_END: Final = re.compile(r"[.!?…](?=\s)|\n")


class VoiceError(Exception):
    """A stage of the turn failed; the message names it."""


class Voice:
    def __init__(self, assistant: Assistant, stt: SpeechToText, tts: TextToSpeech) -> None:
        self._assistant = assistant
        self._stt = stt
        self._tts = tts

    @property
    def sample_rate(self) -> int:
        """Of the audio `speak` yields."""
        return self._tts.sample_rate

    async def hear(self, phrase: AsyncIterable[bytes]) -> Transcript:
        """The phrase, in one of the languages Felix answers in; returns once its audio ends."""
        with _stage("speech to text"):
            return await self._stt.transcribe(phrase, self._assistant.languages)

    async def answer(self, transcript: Transcript, *, actor: Actor) -> Answer:
        return await self._assistant.answer(
            transcript.text, actor=actor, heard_in=transcript.language
        )

    async def speak(
        self, answer: Answer, *, ready: Callable[[str], None] = lambda _: None
    ) -> AsyncIterator[bytes]:
        """The answer's audio as it's synthesized, in whole samples: a sentence at a time, as
        the answer is written. `ready` gets each sentence before its synthesis starts."""
        async for sentence in _whole(answer) if answer.whole else sentences(answer):
            ready(sentence)
            with _stage("text to speech"):
                speech = self._tts.synthesize(sentence, answer.language)
                async for chunk in whole_samples(speech):
                    yield chunk


@contextmanager
def _stage(name: str) -> Iterator[None]:
    """Names the stage that failed; a failure of an inner stage keeps its own name."""
    try:
        yield
    except VoiceError:
        raise
    except Exception as error:
        raise VoiceError(f"{name} failed: {error}") from error


async def sentences(text: AsyncIterable[str]) -> AsyncIterator[str]:
    """Each sentence once it ends, stripped; the text's end ends the last."""
    rest = ""
    async for piece in text:
        rest += piece
        while end := SENTENCE_END.search(rest):
            sentence, rest = rest[: end.end()].strip(), rest[end.end() :]
            if sentence:
                yield sentence
    if sentence := rest.strip():
        yield sentence


async def _whole(answer: Answer) -> AsyncIterator[str]:
    yield await answer.text()


async def whole_samples(audio: AsyncIterable[bytes]) -> AsyncIterator[bytes]:
    """16-bit audio in chunks of whole samples: a network chunk can end mid-sample."""
    rest = b""
    async for chunk in audio:
        data = rest + chunk
        cut = len(data) - len(data) % 2
        rest = data[cut:]
        if cut:
            yield data[:cut]
