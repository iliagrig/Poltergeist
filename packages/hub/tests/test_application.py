import asyncio
import logging
from collections.abc import AsyncIterator, Collection, Mapping
from datetime import UTC, datetime, tzinfo
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel

from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.commands import CommandRegistry
from felix_hub.application.intents import Intent
from felix_hub.application.jobs import InMemory, Jobs
from felix_hub.application.replies import Arg, Replies
from felix_protocol import Actor, CurrentTime, ErrorCode, Failed
from felix_sdk import CommandError, Context, Plugin
from felix_sdk.testing import FakeContext

VIENNA = ZoneInfo("Europe/Vienna")
ANN = Actor(node="test", user="ann")
WINTER = datetime(2026, 12, 13, 13, 5, tzinfo=UTC)
SUMMER = datetime(2026, 7, 13, 13, 5, tzinfo=UTC)
ZONES: list[tzinfo] = []
"""The zones `clock.where` was called with."""


class Stopwatch(BaseModel):
    seconds: int


class Fake(BaseModel):
    kind: str = "current_time"


def clock() -> Plugin:
    plugin = Plugin("clock")

    @plugin.command()
    async def now() -> CurrentTime:
        return CurrentTime(time=WINTER)

    @plugin.command()
    async def summer() -> CurrentTime:
        return CurrentTime(time=SUMMER)

    @plugin.command()
    async def stopwatch() -> Stopwatch:
        return Stopwatch(seconds=3)

    @plugin.command()
    async def tick() -> None:
        pass

    @plugin.command()
    async def alarm() -> None:
        raise CommandError("no_alarm", "No alarm is set.")

    @plugin.command()
    async def broken() -> None:
        raise RuntimeError("bug")

    @plugin.command()
    async def fake() -> Fake:
        return Fake()

    @plugin.command()
    async def where(ctx: Context) -> None:
        ZONES.append(ctx.zone)

    return plugin


class Commands:
    async def match(self, text: str, language: str) -> Intent | None:  # noqa: ARG002 - the port's signature
        command = f"clock.{text}"
        return Intent(command) if command in clock().commands else None


class Packs:
    """Says which message and values it got, so tests see the hub's choice, not a wording."""

    def __init__(self, *languages: str) -> None:
        self.languages = frozenset(languages or ("en", "ru"))

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:
        values = (f"{k}={v.isoformat() if isinstance(v, datetime) else v}" for k, v in args.items())
        return " ".join([language, message, *values])


class Detector:
    """Answers `language` and remembers what it was asked."""

    def __init__(self, language: str | None) -> None:
        self.language = language
        self.asked: list[tuple[str, frozenset[str]]] = []

    async def detect(self, text: str, among: Collection[str]) -> str | None:
        self.asked.append((text, frozenset(among)))
        if self.language == "crash":
            raise RuntimeError("bug")
        return self.language


def reply(
    text: str,
    heard_in: str | None = "en",
    detector: Detector | None = None,
    packs: Packs | None = None,
    zone: tzinfo | None = VIENNA,
) -> Answer:
    """Already read: `said` holds its text."""
    replies = Replies(packs or Packs(), default="en", zone=zone)
    commands = CommandRegistry(clock().commands.values())
    assistant = Assistant(
        Commands(), commands, replies, Jobs(InMemory(), replies), detector=detector
    )

    async def read() -> Answer:
        answer = await assistant.answer(text, heard_in=heard_in, actor=ANN)
        await answer.text()
        return answer

    return asyncio.run(read())


def answer(
    text: str,
    heard_in: str | None = "en",
    detector: Detector | None = None,
    packs: Packs | None = None,
) -> str:
    return reply(text, heard_in, detector, packs).said


def test_a_command_gets_the_homes_zone_else_the_systems() -> None:
    ZONES.clear()
    reply("where")
    reply("where", zone=None)
    home, system = ZONES
    now = datetime.now(UTC)
    assert (home, system.utcoffset(now)) == (VIENNA, now.astimezone().utcoffset())


@pytest.mark.parametrize(
    ("text", "reply"),
    [
        ("now", "en current_time time=2026-12-13T14:05:00+01:00"),
        ("summer", "en current_time time=2026-07-13T15:05:00+02:00"),
        ("stopwatch", "en done"),
        ("tick", "en done"),
        ("alarm", "en failed"),
        ("make me a sandwich", "en not_understood"),
    ],
)
def test_answers(text: str, reply: str) -> None:
    assert answer(text) == reply


def test_the_turns_language_picks_the_pack() -> None:
    assert answer("tick", heard_in="ru") == "ru done"


def test_a_language_without_a_pack_gets_the_default() -> None:
    assert answer("tick", heard_in="de") == "en done"


@pytest.mark.parametrize(("heard_in", "pack"), [("ru", "ru"), ("de", "en"), (None, "en")])
def test_an_answer_names_the_language_its_in(heard_in: str | None, pack: str) -> None:
    assert reply("make me a sandwich", heard_in=heard_in).language == pack


def test_text_gets_its_language_detected_among_the_packs() -> None:
    detector = Detector("ru")
    assert answer("tick", heard_in=None, detector=detector) == "ru done"
    assert detector.asked == [("tick", frozenset({"en", "ru"}))]


def test_the_texts_language_wins_over_the_heard_one() -> None:
    """STT labels a phrase by its first words: "Sultan Morocco …" in Russian came out en."""
    assert answer("tick", heard_in="en", detector=Detector("ru")) == "ru done"


@pytest.mark.parametrize("detector", [Detector(None), Detector("crash")], ids=["unsure", "failed"])
def test_the_heard_language_is_the_turns_if_the_texts_is_unclear(detector: Detector) -> None:
    assert answer("tick", heard_in="ru", detector=detector) == "ru done"


@pytest.mark.parametrize(
    ("detector", "packs"),
    [(None, None), (Detector(None), None), (Detector("ru"), Packs("en"))],
    ids=["no detector", "unsure", "one pack"],
)
def test_otherwise_the_turn_gets_the_default(
    detector: Detector | None, packs: Packs | None
) -> None:
    assert answer("tick", heard_in=None, detector=detector, packs=packs) == "en done"


def test_a_failed_detection_is_logged_and_the_default_used(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert answer("tick", heard_in=None, detector=Detector("crash")) == "en done"
    assert "language detection failed" in caplog.text


def test_the_default_language_needs_a_pack() -> None:
    with pytest.raises(ValueError, match="'de'"):
        Replies(Packs(), default="de", zone=UTC)


def test_a_plugins_message_goes_to_the_log(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        assert answer("alarm") == "en failed"
    assert "No alarm is set." in caplog.text


def test_a_crash_is_logged_and_answered(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        assert answer("broken") == "en failed"
    assert "RuntimeError: bug" in caplog.text


def test_a_result_that_breaks_its_kind_is_a_failure(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        assert answer("fake") == "en failed"
    assert "current_time" in caplog.text


def test_unknown_command_is_a_failure_not_an_exception() -> None:
    outcome = asyncio.run(CommandRegistry([]).invoke("clock.now", None, FakeContext()))
    assert outcome == Failed(
        code=ErrorCode.UNKNOWN_COMMAND, message="There's no command clock.now."
    )


def test_two_plugins_cant_share_a_command() -> None:
    with pytest.raises(ValueError, match=r"clock\.now"):
        CommandRegistry([*clock().commands.values(), *clock().commands.values()])


def test_an_answer_is_read_as_its_written_and_keeps_what_was_read() -> None:
    async def written() -> AsyncIterator[str]:
        yield "Лев "
        yield "Толстой."

    async def read() -> tuple[list[str], str]:
        answer = Answer(written(), "ru")
        return [piece async for piece in answer], answer.said

    assert asyncio.run(read()) == (["Лев ", "Толстой."], "Лев Толстой.")
