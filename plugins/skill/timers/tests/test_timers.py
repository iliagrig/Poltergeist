import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from felix_protocol import ErrorCode
from felix_sdk import CommandError, TimerElapsed
from felix_sdk.testing import FakeContext
from felix_skill_timers import plugin

START = plugin.commands["timers.start"]


def test_a_timer_says_its_end_where_it_was_set() -> None:
    ctx = FakeContext()
    before = datetime.now(UTC)
    result = asyncio.run(START.run(ctx, {"duration": "PT5M"}))
    assert result == {"kind": "timer_started", "duration": "PT5M"}
    [job] = ctx.jobs.jobs
    assert job.announce == TimerElapsed(duration=timedelta(minutes=5)).model_dump(mode="json")
    assert before + timedelta(minutes=5) <= job.at <= datetime.now(UTC) + timedelta(minutes=5)


@pytest.mark.parametrize("duration", ["PT0S", "PT24H1S"])
def test_a_timer_lasts_a_second_to_a_day(duration: str) -> None:
    ctx = FakeContext()
    with pytest.raises(CommandError) as error:
        asyncio.run(START.run(ctx, {"duration": duration}))
    assert error.value.code == ErrorCode.INVALID_ARGS
    assert ctx.jobs.jobs == []
