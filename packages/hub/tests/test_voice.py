import asyncio
from collections.abc import AsyncIterable, AsyncIterator, Collection, Mapping

import pytest

from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.commands import CommandRegistry
from felix_hub.application.intents import Intent
from felix_hub.application.jobs import InMemory, Jobs
from felix_hub.application.replies import Arg, Replies
from felix_hub.application.voice import Voice, VoiceError, addressed, sentences, whole_samples
from felix_protocol import Actor, Wake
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
        self.log: list[str] = []

    async def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        self.log.append(f"synthesize {text}")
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


async def written(*pieces: str) -> AsyncIterator[str]:
    for piece in pieces:
        await asyncio.sleep(0)
        yield piece


@pytest.mark.parametrize(
    ("pieces", "said"),
    [
        (
            ["Токио: сейчас", " 22:05. Там", " уже вечер."],
            ["Токио: сейчас 22:05.", "Там уже вечер."],
        ),
        (["It's 3.5 km! Far", "? Yes… ok"], ["It's 3.5 km!", "Far?", "Yes…", "ok"]),
        (["One\n", "\nTwo.  "], ["One", "Two."]),
        (["", " "], []),
    ],
)
def test_sentences_end_at_a_mark_before_a_space_a_line_break_or_the_texts_end(
    pieces: list[str], said: list[str]
) -> None:
    async def read() -> list[str]:
        return [sentence async for sentence in sentences(written(*pieces))]

    assert asyncio.run(read()) == said


def test_a_written_answer_is_spoken_a_sentence_at_a_time_and_a_packs_at_once() -> None:
    mouth = Mouth()
    turn, _ = voice(mouth=mouth)
    streamed = Answer(written("Ok. ", "Done."), "en")
    collected(turn.speak(streamed, ready=lambda sentence: mouth.log.append(f"ready {sentence}")))
    assert mouth.log == ["ready Ok.", "synthesize Ok.", "ready Done.", "synthesize Done."]
    assert streamed.said == "Ok. Done."
    mouth.log.clear()
    collected(turn.speak(Answer("Ok. Done.", "en")))
    assert mouth.log == ["synthesize Ok. Done."]


def test_a_failing_stage_is_named() -> None:
    turn, _ = voice(RuntimeError("invalid key"))
    with pytest.raises(VoiceError, match="speech to text failed: invalid key"):
        asyncio.run(turn.hear(chunks(b"\x01\x00")))
    turn, _ = voice(mouth=Mouth(fails=True))
    with pytest.raises(VoiceError, match="text to speech failed: quota exceeded"):
        collected(turn.speak(Answer("en done", "en")))


FELIX = ("феликс", "felix")


@pytest.mark.parametrize(
    ("heard", "rest"),
    [
        ("Феликс, который час?", "который час?"),
        ("FELIX который час", "который час"),
        ("Ну, Феликс... который час", "который час"),  # noqa: RUF001 - Cyrillic
        ("эй ну феликс который час", "который час"),
        ("Феликс", ""),
        ("Включи свет на кухне, Феликс", None),
        ("эй ну вот феликс который час", None),
        ("Феникс, который час", None),
        ("Феликсу привет", None),
        ("", None),
    ],
    ids=[
        "first",
        "in latin, upper case",
        "second, after punctuation",
        "third",
        "alone",
        "last",
        "fourth",
        "a confusable",
        "inflected",
        "nothing heard",
    ],
)
def test_a_doubtful_wake_counts_only_if_the_first_words_name_it(
    heard: str, rest: str | None
) -> None:
    got = addressed(Transcript(heard, "ru"), Wake(score=0.6, sure=False, spellings=FELIX))
    assert got == (None if rest is None else Transcript(rest, "ru"))


def test_a_sure_wake_keeps_a_transcript_that_doesnt_name_it() -> None:
    sure = Wake(score=0.9, sure=True, spellings=FELIX)
    assert addressed(Transcript("Фелис, который час", "ru"), sure) == Transcript(
        "Фелис, который час", "ru"
    )
    assert addressed(Transcript("Феликс, который час", "ru"), sure) == Transcript(
        "который час", "ru"
    )


def test_a_spelling_may_be_several_words_and_yo_is_ye() -> None:
    wake = Wake(score=0.6, sure=False, spellings=("окей, фёдор",))
    assert addressed(Transcript("Окей Федор, свет", "ru"), wake) == Transcript("свет", "ru")
