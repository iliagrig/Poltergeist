"""Reply kinds: results the hub can say in every language. See docs/adr/0013."""

from datetime import timedelta
from typing import Final, Literal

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


REPLY_KINDS: Final[tuple[type[Reply], ...]] = (
    CurrentTime,
    TimerStarted,
    TimerElapsed,
    TimersLeft,
    NoTimers,
)
