"""Tells the time."""

from datetime import UTC, datetime

from poltergeist_sdk import CurrentTime, Plugin

plugin = Plugin("clock")


@plugin.command(examples=["what time is it", "what's the time", "tell me the time"])
async def now() -> CurrentTime:
    """Tell the current time."""
    return CurrentTime(time=datetime.now(UTC))
