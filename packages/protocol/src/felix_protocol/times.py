"""Times of day as commands take them. See docs/architecture/intents.md#arguments."""

from typing import Annotated

from pydantic import Field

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
