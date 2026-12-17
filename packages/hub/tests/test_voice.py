import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Collection, Mapping

import pytest

from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.commands import CommandRegistry
from felix_hub.application.intents import Intent
from felix_hub.application.jobs import InMemory, Jobs
from felix_hub.application.replies import Arg, Replies
from felix_hub.application.voice import Voice, VoiceError, whole_samples
from felix_protocol import Actor
from felix_sdk import Plugin, Transcript

ANN = Actor(node="test", user="ann")
TICK = Transcript("tick", "ru")


class Packs:
    languages = frozenset({"en", "ru"})

    def say(self, language: str, message: str, _: Mapping[str, Arg]) -> str:
        return f"{language} {message}"


class Tick:
    async def match(self, text: str, language: str) -> Intent | None:  # noqa: ARG002 - the port's signature
        return Intent("clock.tick") if text == "tick" else None


def assistant() -> Assistant:
    plugin = Plugin("clock")

    @plugin.command()
    async def tick() -> None:
        pass

    replies = Replies(Packs(), default="en", zone=None)
    jobs = Jobs(InMemory(), replies)
    return Assistant(Tick(), CommandRegistry(plugin.commands.values()), replies, jobs)


class Ears:
    """Hears `heard` in whatever audio, and remembers it."""

    def __init__(self, heard: Transcript | Exception) -> None:
        self.heard = heard
        self.audio = b""
        self.among: frozenset[str] = frozenset()

    async def transcribe(self, audio: AsyncIterable[bytes], among: Collection[str]) -> Transcript:
        self.audio = b"".join([chunk async for chunk in audio])
        self.among = frozenset(among)
        if isinstance(self.heard, Exception):
            raise self.heard
        return self.heard


class Mouth:
    """Speaks each word of a text as an odd-sized chunk, so samples straddle chunks."""

    sample_rate = 24_000

    def __init__(self, fails: bool = False) -> None:
        self.fails = fails

    async def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        if self.fails:
            raise RuntimeError("quota exceeded")
        for word in f"{language}|{text}".split():
            yield word.encode() + b"."


def voice(heard: Transcript | Exception = TICK, mouth: Mouth | None = None) -> tuple[Voice, Ears]:
    ears = Ears(heard)
    return Voice(assistant(), ears, mouth or Mouth()), ears


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def collected(audio: AsyncIterable[bytes]) -> list[bytes]:
    async def collect() -> list[bytes]:
        return [chunk async for chunk in audio]

    return asyncio.run(collect())


def test_a_phrase_is_heard_among_the_packs_languages() -> None:
    turn, ears = voice()
    assert asyncio.run(turn.hear(chunks(b"\x01\x00", b"\x02\x00"))) == Transcript("tick", "ru")
    assert ears.audio == b"\x01\x00\x02\x00"
    assert ears.among == {"en", "ru"}


def test_the_answer_is_in_the_heard_language_and_spoken_in_the_answers() -> None:
    turn, _ = voice()
    answer = asyncio.run(turn.answer(Transcript("tick", "ru"), actor=ANN))
    assert (answer.language, asyncio.run(answer.text())) == ("ru", "ru done")
    audio = collected(turn.speak(Answer("ru done", "de")))
    assert b"".join(audio) == b"de|ru.done", "the half sample at the end is dropped"
    assert turn.sample_rate == 24_000
    assert all(len(chunk) % 2 == 0 for chunk in audio)


@pytest.mark.parametrize(
    ("recorded", "pieces"),
    [
        ([b"\x01", b"\x02\x03", b"\x04"], [b"\x01\x02", b"\x03\x04"]),
        ([b"\x01\x02\x03"], [b"\x01\x02"]),
        ([], []),
    ],
)
def test_speech_reaches_the_speaker_in_whole_samples(
    recorded: list[bytes], pieces: list[bytes]
) -> None:
    assert collected(whole_samples(chunks(*recorded))) == pieces


def test_a_failing_stage_is_named() -> None:
    turn, _ = voice(RuntimeError("invalid key"))
    with pytest.raises(VoiceError, match="speech to text failed: invalid key"):
        asyncio.run(turn.hear(chunks(b"\x01\x00")))
    turn, _ = voice(mouth=Mouth(fails=True))
    with pytest.raises(VoiceError, match="text to speech failed: quota exceeded"):
        collected(turn.speak(Answer("en done", "en")))
