from dataclasses import dataclass
from typing import Protocol

from pydantic import JsonValue


@dataclass(frozen=True)
class Intent:
    command: str
    args: JsonValue = None


class IntentMatcher(Protocol):
    """Finds the command a phrase asks for, or None if unsure: docs/adr/0012."""

    async def match(self, text: str) -> Intent | None: ...
