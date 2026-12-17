"""Reply kinds: results the hub can say in every language. See docs/adr/0013."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Final, Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field

from felix_protocol.arithmetic import Arithmetic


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


class Calculated(Reply, frozen=True):
    """An expression and its result, rounded as it should be said."""

    kind: Literal["calculated"] = "calculated"
    expression: Arithmetic
    result: Decimal
    approximate: bool = False
    """Whether `result` was rounded: «примерно 33,33»."""


class CannotCalculate(Reply, frozen=True):
    """An expression without an answer to say."""

    kind: Literal["cannot_calculate"] = "cannot_calculate"
    reason: Literal["division_by_zero", "too_big", "not_real"]


type Condition = Literal[
    "clear", "partly_cloudy", "overcast", "fog", "drizzle", "rain", "snow", "thunderstorm"
]
"""The weather in a word each pack has."""
type Celsius = int
type Percent = Annotated[int, Field(ge=0, le=100)]


class WeatherNow(Reply, frozen=True):
    """The weather now at home, or in `zone`, named by its city."""

    kind: Literal["weather_now"] = "weather_now"
    temperature: Celsius
    condition: Condition
    precipitation_chance: Percent
    """Today's."""
    zone: ZoneInfo | None = None


class WeatherOn(Reply, frozen=True):
    """The weather on `date` at home, or in `zone`."""

    kind: Literal["weather_on"] = "weather_on"
    date: date
    low: Celsius
    high: Celsius
    condition: Condition
    precipitation_chance: Percent
    zone: ZoneInfo | None = None


class NoForecast(Reply, frozen=True):
    """No forecast for `date`: it's past, or too far ahead."""

    kind: Literal["no_forecast"] = "no_forecast"
    date: date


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
    Calculated,
    CannotCalculate,
    WeatherNow,
    WeatherOn,
    NoForecast,
    TimerStarted,
    TimerElapsed,
    TimersLeft,
    NoTimers,
    TimerCancelled,
    SoonestTimerCancelled,
    NoSuchTimer,
    WhichTimer,
)
