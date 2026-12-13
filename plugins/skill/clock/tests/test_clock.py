import asyncio
from datetime import UTC, datetime, timedelta

from poltergeist_sdk.testing import FakeContext
from poltergeist_skill_clock import now, plugin


def test_now_is_the_current_instant() -> None:
    assert abs(asyncio.run(now()).time - datetime.now(UTC)) < timedelta(seconds=1)


def test_now_returns_a_reply_kind() -> None:
    result = asyncio.run(plugin.commands["clock.now"].run(FakeContext(), None))
    assert isinstance(result, dict)
    assert result["kind"] == "current_time"


def test_every_reply_belongs_to_a_command() -> None:
    assert plugin.replies("en").keys() == {"clock.now"}
