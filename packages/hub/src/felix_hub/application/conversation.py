"""Each node's last minutes of talk, for the agent. See docs/architecture/agent.md#conversation."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

KEEP: Final = timedelta(minutes=10)
"""From a conversation's last turn: a phrase after that starts another."""
TURNS: Final = 20
"""The most a conversation keeps, so the prompt stays small."""


@dataclass(frozen=True)
class Exchange:
    """A turn as its conversation keeps it."""

    phrase: str
    """Without the name."""
    language: str
    """The reply's."""
    at: datetime
    reply: str
    """As spoken."""


class Conversations:
    """In memory: a restart forgets them."""

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._now = now
        self._turns: dict[str, list[Exchange]] = {}

    def of(self, node: str) -> tuple[Exchange, ...]:
        """The node's conversation, oldest turn first."""
        turns = self._turns.get(node, [])
        if turns and self._now() - turns[-1].at > KEEP:
            del self._turns[node]
            return ()
        return tuple(turns)

    def add(self, node: str, phrase: str, language: str, reply: str) -> None:
        if not reply.strip():
            return  # nothing was said, and an LLM takes no empty reply back
        turns = [*self.of(node), Exchange(phrase, language, self._now(), reply)]
        self._turns[node] = turns[-TURNS:]
