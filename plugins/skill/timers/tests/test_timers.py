import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from felix_protocol import ErrorCode
from felix_sdk import CommandError, TimerElapsed, TimersLeft
from felix_sdk.jobs import Job
from felix_sdk.testing import FakeContext
from felix_skill_timers import plugin

START = plugin.commands["timers.start"]
LEFT = plugin.commands["timers.left"]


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


def test_left_says_each_timer_soonest_first() -> None:
    ctx = FakeContext()
    asyncio.run(START.run(ctx, {"duration": "PT12M"}))
    asyncio.run(START.run(ctx, {"duration": "PT5M"}))
    left = TimersLeft.model_validate(asyncio.run(LEFT.run(ctx, None))).left
    assert [round(each.total_seconds() / 60) for each in left] == [5, 12]


def test_left_with_no_timers_says_so() -> None:
    assert asyncio.run(LEFT.run(FakeContext(), None)) == {"kind": "no_timers"}


def test_a_timer_ending_now_has_nothing_left() -> None:
    ctx = FakeContext()
    ctx.jobs.jobs.append(Job(id="1", at=datetime.now(UTC) - timedelta(seconds=1), announce={}))
    assert asyncio.run(LEFT.run(ctx, None)) == {"kind": "timers_left", "left": ["PT0S"]}
