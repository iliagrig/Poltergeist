"""Replies a command leaves for later. See docs/architecture/jobs.md."""

from datetime import datetime
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, JsonValue

from felix_protocol import Reply


class Job(BaseModel, frozen=True):
    """A reply the hub says once `at` comes, on the node it was scheduled from."""

    id: str
    at: AwareDatetime
    announce: JsonValue
    """The reply, as JSON."""


class Jobs(Protocol):
    """The plugin's jobs, scheduled from the caller's node."""

    async def schedule(self, at: datetime, *, announce: Reply) -> Job:
        """`at` needs a time zone; `announce` must be a reply kind, so every language says it."""
        ...

    async def scheduled(self) -> list[Job]:
        """Those not yet said, soonest first."""
        ...

    async def cancel(self, job: Job) -> bool:
        """False if it's being said or gone."""
        ...
