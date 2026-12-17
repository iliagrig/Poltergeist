import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import JsonValue, TypeAdapter

from felix_protocol import ErrorCode
from felix_sdk import CommandError, TimerElapsed, TimersLeft
from felix_sdk.jobs import Job
from felix_sdk.testing import FakeContext
from felix_skill_timers import plugin

START = plugin.commands["timers.start"]
LEFT = plugin.commands["timers.left"]
CANCEL = plugin.commands["timers.cancel"]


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


def started(*durations: str) -> FakeContext:
    ctx = FakeContext()
    for duration in durations:
        asyncio.run(START.run(ctx, {"duration": duration}))
    return ctx


def set_for(ctx: FakeContext) -> list[timedelta]:
    return [TimerElapsed.model_validate(job.announce).duration for job in ctx.jobs.jobs]


@pytest.mark.parametrize(
    ("timers", "args", "reply", "left"),
    [
        (["PT5M"], {}, {"kind": "timer_cancelled", "duration": "PT5M"}, []),
        (["PT5M", "PT12M"], {}, {"kind": "which_timer"}, ["PT5M", "PT12M"]),
        ([], {}, {"kind": "no_timers"}, []),
        ([], {"duration": "PT5M"}, {"kind": "no_timers"}, []),
        (
            ["PT5M", "PT12M"],
            {"duration": "PT12M"},
            {"kind": "timer_cancelled", "duration": "PT12M"},
            ["PT5M"],
        ),
        (
            ["PT5M"],
            {"duration": "PT10M"},
            {"kind": "no_such_timer", "duration": "PT10M"},
            ["PT5M"],
        ),
    ],
)
def test_cancel_takes_the_only_timer_or_the_one_set_for_the_duration(
    timers: list[str], args: JsonValue, reply: JsonValue, left: list[str]
) -> None:
    ctx = started(*timers)
    assert asyncio.run(CANCEL.run(ctx, args)) == reply
    assert set_for(ctx) == [TypeAdapter(timedelta).validate_python(each) for each in left]


def test_of_timers_set_for_the_same_duration_cancel_takes_the_soonest() -> None:
    ctx = started("PT5M", "PT5M")
    first, second = ctx.jobs.jobs
    soonest = first.model_copy(update={"at": first.at - timedelta(seconds=30)})
    ctx.jobs.jobs[:] = [second, soonest]
    reply = asyncio.run(CANCEL.run(ctx, {"duration": "PT5M"}))
    assert reply == {"kind": "soonest_timer_cancelled", "duration": "PT5M"}
    assert ctx.jobs.jobs == [second]


def test_a_timer_that_has_just_ended_cant_be_cancelled() -> None:
    ctx = started("PT5M")

    async def ended(job: Job) -> bool:  # noqa: ARG001 - said by now
        return False

    ctx.jobs.cancel = ended  # type: ignore[method-assign]
    assert asyncio.run(CANCEL.run(ctx, {})) == {"kind": "no_timers"}
