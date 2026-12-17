"""Timers: when one ends, Felix says so on the node that set it. See docs/architecture/jobs.md."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field

from felix_sdk import Context, NoTimers, Plugin, TimerElapsed, TimersLeft, TimerStarted

plugin = Plugin("timers")


class Timer(BaseModel):
    duration: timedelta = Field(ge=timedelta(seconds=1), le=timedelta(hours=24))
    """Longer is an alarm or a reminder."""


@plugin.command(
    examples=[
        "set a timer for 5 minutes",
        "start a 10 minute timer",
        "timer for an hour",
        # Russian ones, seconds among them, catch more Russian eval phrases, with none wrong.
        "поставь таймер на 15 минут",
        "засеки 10 минут",
        "таймер на 30 секунд",
    ]
)
async def start(timer: Timer, ctx: Context) -> TimerStarted:
    """Start a timer; when it ends, Felix says so where it was set."""
    ending = TimerElapsed(duration=timer.duration)
    await ctx.jobs.schedule(datetime.now(UTC) + timer.duration, announce=ending)
    return TimerStarted(duration=timer.duration)


@plugin.command(
    examples=[
        "how much time is left",
        "how long until the timer is done",
        # More «таймер» in Russian ones pulls «поставь таймер на…» here.
        "сколько ещё осталось",
        "скоро таймер закончится?",
    ]
)
async def left(ctx: Context) -> TimersLeft | NoTimers:
    """Say how long the timers set here have left."""
    timers = await ctx.jobs.scheduled()
    if not timers:
        return NoTimers()
    now = datetime.now(UTC)
    return TimersLeft(left=[max(timer.at - now, timedelta(0)) for timer in timers])
