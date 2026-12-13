"""Tells the time."""

from datetime import UTC, datetime
from importlib.resources import files

from poltergeist_sdk import CurrentTime, Plugin

plugin = Plugin("clock", replies=files(__name__) / "replies")


@plugin.command(examples=["what time is it", "what's the time", "tell me the time"])
async def now() -> CurrentTime:
    """Tell the current time."""
    return CurrentTime(time=datetime.now(UTC))
