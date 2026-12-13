"""Tells the time."""

from datetime import UTC, datetime
from importlib.resources import files

from pydantic import BaseModel

from poltergeist_sdk import Plugin

plugin = Plugin("clock", replies=files(__name__) / "replies")


class Now(BaseModel):
    time: datetime


@plugin.command(examples=["what time is it", "what's the time", "tell me the time"])
async def now() -> Now:
    """Tell the current time."""
    return Now(time=datetime.now(UTC))
