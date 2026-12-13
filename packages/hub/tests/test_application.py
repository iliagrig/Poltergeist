import asyncio
import logging
from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import BaseModel

from poltergeist_hub.application.assistant import DONE, FAILED, NOT_UNDERSTOOD, Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import Intent
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor, ErrorCode, Failed
from poltergeist_sdk import CommandError, Plugin
from poltergeist_sdk.testing import FakeContext

VIENNA_WINTER = timezone(timedelta(hours=1))
ANN = Actor(node="test", user="ann")


class Now(BaseModel):
    time: datetime


def clock() -> Plugin:
    plugin = Plugin("clock")

    @plugin.command()
    async def now() -> Now:
        return Now(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC))

    @plugin.command()
    async def alarm() -> None:
        raise CommandError("no_alarm", "No alarm is set.")

    @plugin.command()
    async def tick() -> None:
        pass

    @plugin.command()
    async def broken() -> None:
        raise RuntimeError("bug")

    return plugin


class PhraseBook:
    async def match(self, text: str) -> Intent | None:
        return Intent(f"clock.{text}") if text in {"now", "alarm", "tick", "broken"} else None


def assistant() -> Assistant:
    templates = {
        "clock.now": "It's {time:time}.",
        NOT_UNDERSTOOD: "Sorry?",
        DONE: "Done.",
        FAILED: "Sorry: {message}",
    }
    commands = CommandRegistry(clock().commands.values())
    return Assistant(PhraseBook(), commands, Replies(templates, VIENNA_WINTER))


@pytest.mark.parametrize(
    ("text", "reply"),
    [
        ("now", "It's 14:05."),
        ("tick", "Done."),
        ("alarm", "Sorry: No alarm is set."),
        ("make me a sandwich", "Sorry?"),
    ],
)
def test_answers(text: str, reply: str) -> None:
    assert asyncio.run(assistant().answer(text, ANN)) == reply


def test_a_crash_is_logged_and_answered(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR):
        assert asyncio.run(assistant().answer("broken", ANN)) == "Sorry: clock.broken crashed."
    assert "RuntimeError: bug" in caplog.text


def test_unknown_command_is_a_failure_not_an_exception() -> None:
    outcome = asyncio.run(CommandRegistry([]).invoke("clock.now", None, FakeContext()))
    assert outcome == Failed(
        code=ErrorCode.UNKNOWN_COMMAND, message="There's no command clock.now."
    )


def test_two_plugins_cant_share_a_command() -> None:
    with pytest.raises(ValueError, match=r"clock\.now"):
        CommandRegistry([*clock().commands.values(), *clock().commands.values()])


def test_templates_cant_reach_into_values() -> None:
    replies = Replies({"leak": "{time.__class__}"}, UTC)
    with pytest.raises(ValueError, match="plain name"):
        replies.render("leak", {"time": "now"})
