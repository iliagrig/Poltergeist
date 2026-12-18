"""Work a command leaves for later. See docs/architecture/jobs.md."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, JsonValue

from felix_protocol import Reply

type JobHandler = Callable[..., Awaitable[BaseModel | None]]
"""A plugin's `@plugin.job`: it runs once its job is due, and the hub says the reply it returns."""


class Job(BaseModel, frozen=True):
    """What the hub does once `at` comes, on the node it was scheduled from: says `announce`, or
    runs a handler with `args` and says its reply."""

    id: str
    at: AwareDatetime
    announce: JsonValue = None
    """The reply, as JSON; None for a handler's job."""
    args: JsonValue = None
    """The handler's arguments, as JSON; None for a reply's job."""
    elsewhere: bool = False
    """If its node is away once due, the others that are connected say it, then why."""


class Jobs(Protocol):
    """The plugin's jobs, scheduled from the caller's node."""

    async def schedule(
        self,
        at: datetime,
        *,
        announce: Reply | None = None,
        run: JobHandler | None = None,
        args: BaseModel | None = None,
        elsewhere: bool = False,
    ) -> Job:
        """`at` needs a time zone. Give `announce`, a reply kind, so every language says it; or
        `run`, a handler of this plugin, with its `args`. The same handler job scheduled twice is
        kept once, so a handler that sets its next job may run again. `elsewhere`: if its node is
        away once due, say it on the connected ones, then why."""
        ...

    async def scheduled(self) -> list[Job]:
        """Those not yet due, soonest first."""
        ...

    async def cancel(self, job: Job) -> bool:
        """False if it's due or gone."""
        ...
