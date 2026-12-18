"""Alarms: each rings on the node that set it, at the home's time. See docs/architecture/jobs.md."""

import datetime as dt
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from felix_sdk import (
    WEEKDAYS,
    AlarmCancelled,
    AlarmInPast,
    AlarmRinging,
    Alarms,
    AlarmSet,
    CommandError,
    Context,
    Job,
    ListedAlarm,
    NoAlarms,
    NoSuchAlarm,
    Plugin,
    SoonestAlarmCancelled,
    TwelveHour,
    Weekdays,
    WhichAlarm,
)

NO_ZONE = "no_zone"
TOO_FAR = "too_far"
DAYS_AHEAD = 366
"""A day further off is more likely misheard than meant."""


class AlarmsConfig(BaseModel):
    elsewhere: bool = Field(
        default=True,
        description="Its node off when due: ring on the connected ones, then apologize",
    )


plugin = Plugin("alarms", config=AlarmsConfig)


class Alarm(BaseModel):
    time: dt.time
    twelve_hour: TwelveHour = False
    day: dt.date | None = None
    """None: the next such time, today or tomorrow."""
    days: Weekdays = frozenset()


class Ring(BaseModel):
    """A ring's job: the time of day it was set for, and the days it repeats on."""

    time: dt.time
    days: Weekdays = frozenset()


class Cancel(BaseModel):
    time: dt.time | None = None
    """What the alarm was set for; without it, the only alarm."""
    twelve_hour: TwelveHour = False


@plugin.command(
    examples=[
        "wake me up at 7 am",
        "set an alarm for 6:30",
        "set an alarm for tomorrow at 8",
        "set an alarm for 7 on weekdays",
        "разбуди меня в 7 утра",
        "поставь будильник на 6:30",
        "будильник на завтра на восемь",
        "будильник по будням на семь",
    ]
)
async def set(alarm: Alarm, config: AlarmsConfig, ctx: Context) -> AlarmSet | AlarmInPast:  # noqa: A001 - its command's name
    """Set an alarm, once or on weekdays; Felix rings it where it was set."""
    now = _now(_home(ctx))
    times = _either_half(alarm.time) if alarm.twelve_hour else (alarm.time,)
    if alarm.day and alarm.day - now.date() > timedelta(days=DAYS_AHEAD):
        raise CommandError(TOO_FAR, f"{alarm.day} is over a year ahead")
    if alarm.days:
        days = _on(alarm.days, alarm.day or now.date())
    elif alarm.day:
        days = [alarm.day]
    else:
        days = [now.date(), now.date() + timedelta(days=1)]
    at = _soonest(now, times, days)
    if at is None:  # only on a day given: its times are gone
        return AlarmInPast(at=datetime.combine(days[0], times[0], tzinfo=now.tzinfo))
    ring_ = Ring(time=at.time(), days=alarm.days)
    await ctx.jobs.schedule(at, run=ring, args=ring_, elsewhere=config.elsewhere)
    return AlarmSet(at=at, days=alarm.days)


@plugin.job
async def ring(alarm: Ring, config: AlarmsConfig, ctx: Context) -> AlarmRinging:
    """Once due, as whoever set it. A repeating alarm sets its next ring first, so it keeps it
    even if no node hears this one."""
    now = _now(_home(ctx))
    if alarm.days:
        then = _soonest(now, (alarm.time,), _on(alarm.days, now.date()))
        if then:
            await ctx.jobs.schedule(then, run=ring, args=alarm, elsewhere=config.elsewhere)
    return AlarmRinging(at=datetime.combine(now.date(), alarm.time, tzinfo=now.tzinfo))


@plugin.command(
    examples=[
        "what alarms do I have",
        "is my alarm set",
        "какие будильники стоят",
        "на сколько стоит будильник",
    ]
)
async def list(ctx: Context) -> Alarms | NoAlarms:  # noqa: A001 - its command's name
    """Say the alarms set here, soonest first."""
    alarms = await ctx.jobs.scheduled()
    if not alarms:
        return NoAlarms()
    return Alarms(alarms=tuple(ListedAlarm(at=job.at, days=_ring(job).days) for job in alarms))


@plugin.command(
    examples=[
        "cancel the alarm",
        "cancel the alarm for 6:30",
        "turn off my 7 am alarm",
        "отмени будильник на 7 утра",
        "не надо меня будить",
        "будильник больше не нужен",
    ]
)
async def cancel(
    which: Cancel, ctx: Context
) -> AlarmCancelled | SoonestAlarmCancelled | NoSuchAlarm | NoAlarms | WhichAlarm:
    """Cancel an alarm set here: the only one, or the one set for a time."""
    alarms = await ctx.jobs.scheduled()
    if not alarms:
        return NoAlarms()
    if which.time is None:
        if len(alarms) > 1:
            return WhichAlarm()
        matching = alarms
    else:
        times = _either_half(which.time) if which.twelve_hour else (which.time,)
        matching = [job for job in alarms if _ring(job).time in times]
        if not matching:
            return NoSuchAlarm(time=which.time)
    soonest = matching[0]
    if not await ctx.jobs.cancel(soonest):  # it is ringing now
        return NoAlarms() if which.time is None else NoSuchAlarm(time=which.time)
    days = _ring(soonest).days
    if len(matching) > 1:
        return SoonestAlarmCancelled(at=soonest.at, days=days)
    return AlarmCancelled(at=soonest.at, days=days)


def _now(zone: ZoneInfo) -> datetime:
    return datetime.now(zone)


def _home(ctx: Context) -> ZoneInfo:
    """A fixed offset would ring an hour off after a DST switch."""
    if not isinstance(ctx.zone, ZoneInfo):
        raise CommandError(
            NO_ZONE, f"alarms need hub.timezone, an IANA zone such as Europe/Vienna, not {ctx.zone}"
        )
    return ctx.zone


def _either_half(time: dt.time) -> tuple[dt.time, dt.time]:
    """«в 7»: 7:00 or 19:00."""
    return time, time.replace(hour=(time.hour + 12) % 24)


def _on(days: Weekdays, start: dt.date) -> Sequence[dt.date]:
    """Those of the 8 days from `start` that are among `days`: a week, and `start`'s next week
    in case its time is gone."""
    week = (start + timedelta(days=n) for n in range(8))
    return [day for day in week if WEEKDAYS[day.weekday()] in days]


def _soonest(now: datetime, times: Iterable[dt.time], days: Iterable[dt.date]) -> datetime | None:
    """The first ring after `now`. A time a DST switch skips, 02:30 in March, rings at 03:30."""
    rings = (datetime.combine(day, time, tzinfo=now.tzinfo) for day in days for time in times)
    return min((at for at in rings if at > now), default=None)


def _ring(job: Job) -> Ring:
    return Ring.model_validate(job.args)
