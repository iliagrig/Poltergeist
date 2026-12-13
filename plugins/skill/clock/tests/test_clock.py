import asyncio
from datetime import UTC, datetime, timedelta

from poltergeist_skill_clock import now, plugin


def test_now_is_an_instant_not_a_wall_clock() -> None:
    time = asyncio.run(now()).time
    assert time.tzinfo is not None
    assert abs(time - datetime.now(UTC)) < timedelta(seconds=1)


def test_every_reply_belongs_to_a_command() -> None:
    assert plugin.replies("en").keys() == {"clock.now"}
