from typing import Protocol

from felix_protocol import Actor
from felix_sdk.jobs import Jobs


class Context(Protocol):
    """What a command handler can see and do. The hub provides it."""

    @property
    def actor(self) -> Actor: ...

    @property
    def jobs(self) -> Jobs:
        """Replies to say later on the caller's node, such as a timer's end."""
        ...
