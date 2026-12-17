"""Reply kinds: results the hub can say in every language. See docs/adr/0013."""

from datetime import date, timedelta
from typing import Final, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field


class Reply(BaseModel, frozen=True):
    """A result the hub can say in every language.

    Subclass a kind to add fields for other callers; the hub says only the kind's own fields.
    """

    kind: str


class CurrentTime(Reply, frozen=True):
    """The time now."""

    kind: Literal["current_time"] = "current_time"
    time: AwareDatetime


class TimeIn(Reply, frozen=True):
    """The time now in `zone`, named by its city."""

    kind: Literal["time_in"] = "time_in"
    time: AwareDatetime
    zone: ZoneInfo


class WeekdayOf(Reply, frozen=True):
    """The day of the week `date` falls on; for today, the date too."""

    kind: Literal["weekday_of"] = "weekday_of"
    date: date


class DaysUntil(Reply, frozen=True):
    """`days` between today, at home, and `date`, before or after it."""

    kind: Literal["days_until"] = "days_until"
    date: date
    days: int = Field(ge=0)


class TimerStarted(Reply, frozen=True):
    """A timer started: it ends after `duration`."""

    kind: Literal["timer_started"] = "timer_started"
    duration: timedelta


class TimerElapsed(Reply, frozen=True):
    """A timer ended; `duration` is what it was set to."""

    kind: Literal["timer_elapsed"] = "timer_elapsed"
    duration: timedelta


class TimersLeft(Reply, frozen=True):
    """How long each running timer has left, soonest first."""

    kind: Literal["timers_left"] = "timers_left"
    left: list[timedelta] = Field(min_length=1)


class NoTimers(Reply, frozen=True):
    """No timer is running."""

    kind: Literal["no_timers"] = "no_timers"


class TimerCancelled(Reply, frozen=True):
    """A timer is cancelled; `duration` is what it was set to."""

    kind: Literal["timer_cancelled"] = "timer_cancelled"
    duration: timedelta


class SoonestTimerCancelled(Reply, frozen=True):
    """Of several timers set to `duration`, the one ending first is cancelled."""

    kind: Literal["soonest_timer_cancelled"] = "soonest_timer_cancelled"
    duration: timedelta


class NoSuchTimer(Reply, frozen=True):
    """No timer is set to `duration`, so none is cancelled."""

    kind: Literal["no_such_timer"] = "no_such_timer"
    duration: timedelta


class WhichTimer(Reply, frozen=True):
    """Several timers run, so none is cancelled until the user says which."""

    kind: Literal["which_timer"] = "which_timer"


REPLY_KINDS: Final[tuple[type[Reply], ...]] = (
    CurrentTime,
    TimeIn,
    WeekdayOf,
    DaysUntil,
    TimerStarted,
    TimerElapsed,
    TimersLeft,
    NoTimers,
    TimerCancelled,
    SoonestTimerCancelled,
    NoSuchTimer,
    WhichTimer,
)
