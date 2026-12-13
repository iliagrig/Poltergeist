from typing import Protocol

from poltergeist_protocol import Actor


class Context(Protocol):
    """What a command handler can see and do. The hub provides it."""

    @property
    def actor(self) -> Actor: ...
