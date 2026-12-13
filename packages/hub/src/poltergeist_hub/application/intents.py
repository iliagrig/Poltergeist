import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import JsonValue

from poltergeist_protocol import CommandSpec
from poltergeist_sdk import Embedder

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Intent:
    command: str
    args: JsonValue = None


class IntentMatcher(Protocol):
    """Finds the command a phrase asks for, or None if unsure: docs/adr/0012."""

    async def match(self, text: str) -> Intent | None: ...


class SemanticMatcher:
    """The command whose example is nearest in meaning, if near enough and clearly ahead.

    See docs/architecture/intents.md.
    """

    def __init__(self, embedder: Embedder, commands: Sequence[str], examples: NDArray[np.float64]):
        self._embedder = embedder
        self._commands = commands
        self._examples = examples

    @classmethod
    async def create(cls, embedder: Embedder, specs: Iterable[CommandSpec]) -> Self:
        """Embeds every example once. Commands that need arguments wait for argument parsers."""
        pairs = [(s.name, example) for s in specs if not _needs_args(s) for example in s.examples]
        vectors = await embedder.embed([example for _, example in pairs])
        return cls(embedder, [name for name, _ in pairs], _unit(vectors))

    async def ranked(self, text: str) -> list[tuple[str, float]]:
        """Commands by how close their nearest example is to `text`, closest first."""
        if not self._commands:
            return []
        similarities = self._examples @ _unit(await self._embedder.embed([text]))[0]
        nearest: dict[str, float] = {}
        for command, similarity in zip(self._commands, similarities.tolist(), strict=True):
            nearest[command] = max(nearest.get(command, -1.0), similarity)
        return sorted(nearest.items(), key=lambda item: item[1], reverse=True)

    async def match(self, text: str) -> Intent | None:
        ranked = await self.ranked(text)
        if not ranked:
            return None
        (command, best), runner_up = ranked[0], ranked[1][1] if len(ranked) > 1 else -1.0
        sure = best >= self._embedder.threshold and best - runner_up >= self._embedder.margin
        log.debug("%r: %s at %.2f, runner-up at %.2f, %s", text, command, best, runner_up, sure)
        return Intent(command) if sure else None


def _needs_args(spec: CommandSpec) -> bool:
    return bool(spec.args_schema and spec.args_schema.get("required"))


def _unit(vectors: Sequence[Sequence[float]]) -> NDArray[np.float64]:
    if not vectors:
        return np.empty((0, 0))
    array = np.asarray(vectors, dtype=np.float64)
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    return array / np.where(norms == 0, 1, norms)
