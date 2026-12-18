"""Times of day and weekdays as commands take them. See docs/architecture/intents.md#arguments."""

from typing import Annotated, Final, Literal, get_args

from pydantic import Field, PlainSerializer

TwelveHour = Annotated[
    bool,
    Field(
        # For an LLM, which writes it from its JSON Schema: docs/architecture/agent.md#prompt
        description=(
            "True if the hour was said from 1 to 12 without am or pm, so the time may be 12 hours "
            "later; the command picks the sooner"
        ),
        json_schema_extra={"format": "twelve_hour"},
    ),
]
"""Beside a `time`: «в 7» may be 7:00 or 19:00, «в 7 утра» may not."""

type Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS: Final[tuple[Weekday, ...]] = get_args(Weekday.__value__)
"""Monday first, as `date.weekday()` counts."""


def _in_order(days: frozenset[Weekday]) -> list[Weekday]:
    return sorted(days, key=WEEKDAYS.index)


Weekdays = Annotated[
    frozenset[Weekday],
    PlainSerializer(_in_order, return_type=list[Weekday]),
    Field(
        description="The weekdays it repeats on; none: once",
        json_schema_extra={"format": "weekdays"},
    ),
]
"""«по будням»: Monday to Friday. Written Monday first, so the same days give the same JSON."""
