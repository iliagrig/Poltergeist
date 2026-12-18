"""Timers: when one ends, Felix says so on the node that set it. See docs/architecture/jobs.md."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field

from felix_sdk import (
    Context,
    Job,
    NoSuchTimer,
    NoTimers,
    Plugin,
    SoonestTimerCancelled,
    TimerCancelled,
    TimerElapsed,
    TimersLeft,
    TimerStarted,
    WhichTimer,
)

plugin = Plugin("timers")


class Timer(BaseModel):
    duration: timedelta = Field(ge=timedelta(seconds=1), le=timedelta(hours=24))
    """Longer is an alarm or a reminder."""


class Cancel(BaseModel):
    duration: timedelta | None = None
    """What the timer was set to; without it, the only timer."""


@plugin.command(
    examples=[
        "set a timer for 5 minutes",
        "start a 10 minute timer",
        "timer for an hour",
        # Russian ones, seconds among them, catch more Russian eval phrases, with none wrong.
        "поставь таймер на 15 минут",
        "засеки 10 минут",
        "таймер на 30 секунд",
        # Alarms' «будильник на…» pull «таймер на час» close; hours pull it back.
        "таймер на три часа",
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


@plugin.command(
    examples=[
        # Shaped like start's, so a duration doesn't pull a cancel there.
        "cancel the 10 minute timer",
        "cancel my timer",
        "отмени таймер на 15 минут",
        # Not «выключи таймер»: it pulls «выключи свет» close.
        "не надо таймер",
    ]
)
async def cancel(
    which: Cancel, ctx: Context
) -> TimerCancelled | SoonestTimerCancelled | NoSuchTimer | NoTimers | WhichTimer:
    """Cancel a timer set here: the only one, or the one set for a duration."""
    timers = await ctx.jobs.scheduled()
    if not timers:
        return NoTimers()
    if which.duration is None:
        if len(timers) > 1:
            return WhichTimer()
        matching = timers
    else:
        matching = [timer for timer in timers if _set_for(timer) == which.duration]
        if not matching:
            return NoSuchTimer(duration=which.duration)
    soonest = matching[0]
    if not await ctx.jobs.cancel(soonest):  # it has just ended and is being said
        return NoTimers() if which.duration is None else NoSuchTimer(duration=which.duration)
    if len(matching) > 1:
        return SoonestTimerCancelled(duration=_set_for(soonest))
    return TimerCancelled(duration=_set_for(soonest))


def _set_for(timer: Job) -> timedelta:
    return TimerElapsed.model_validate(timer.announce).duration
