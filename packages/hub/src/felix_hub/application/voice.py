"""A voice turn: hear a phrase, answer it, speak the answer. See docs/architecture/voice.md."""

import re
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from typing import Final

from felix_hub.application.assistant import Answer, Assistant
from felix_protocol import Actor, Wake
from felix_sdk import SpeechToText, TextToSpeech, Transcript

NAMED_WITHIN: Final = 3
"""The name counts among a transcript's first words: «ну, Феликс, …» names it too."""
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

    @property
    def judges_follow_ups(self) -> bool:
        return self._assistant.judges_follow_ups

    async def answer(
        self, transcript: Transcript, *, actor: Actor, follow_up: bool = False
    ) -> Answer:
        return await self._assistant.answer(
            transcript.text, actor=actor, heard_in=transcript.language, follow_up=follow_up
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


def addressed(transcript: Transcript, wake: Wake) -> Transcript | None:
    """The words after the name: «Феликс, который час» → «который час».

    None if a doubtful wake's transcript doesn't name the word. A sure wake keeps all of such a
    transcript: speech to text may have misspelled the name.
    """
    after = named(transcript, wake.spellings)
    if after is None and wake.sure:
        return transcript
    return after


def named(transcript: Transcript, spellings: Sequence[str]) -> Transcript | None:
    """The words after the name, if one of the first words is one of its `spellings`."""
    words = [(_plain(word.group()), word.end()) for word in re.finditer(r"\w+", transcript.text)]
    names = [[_plain(word) for word in re.findall(r"\w+", spelling)] for spelling in spellings]
    for start in range(min(NAMED_WITHIN, len(words))):
        for name in names:
            if name and [word for word, _ in words[start : start + len(name)]] == name:
                _, end = words[start + len(name) - 1]
                return replace(transcript, text=re.sub(r"^\W+", "", transcript.text[end:]))
    return None


def _plain(word: str) -> str:
    return word.lower().replace("ё", "е")  # noqa: RUF001 - Cyrillic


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
