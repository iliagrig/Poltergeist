import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel

from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import Intent
from poltergeist_hub.application.replies import Arg, Replies
from poltergeist_protocol import Actor, CurrentTime, ErrorCode, Failed
from poltergeist_sdk import CommandError, Plugin
from poltergeist_sdk.testing import FakeContext

VIENNA = ZoneInfo("Europe/Vienna")
ANN = Actor(node="test", user="ann")
WINTER = datetime(2026, 12, 13, 13, 5, tzinfo=UTC)
SUMMER = datetime(2026, 7, 13, 13, 5, tzinfo=UTC)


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

    return plugin


class Commands:
    async def match(self, text: str) -> Intent | None:
        command = f"clock.{text}"
        return Intent(command) if command in clock().commands else None


class Packs:
    """Says which message and values it got, so tests see the hub's choice, not a wording."""

    languages = frozenset({"en", "ru"})

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:
        values = (f"{k}={v.isoformat() if isinstance(v, datetime) else v}" for k, v in args.items())
        return " ".join([language, message, *values])


def answer(text: str, language: str = "en") -> str:
    replies = Replies(Packs(), default="en", zone=VIENNA)
    assistant = Assistant(Commands(), CommandRegistry(clock().commands.values()), replies)
    return asyncio.run(assistant.answer(text, language=language, actor=ANN))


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
    assert answer("tick", language="ru") == "ru done"


def test_a_language_without_a_pack_gets_the_default() -> None:
    assert answer("tick", language="de") == "en done"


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
