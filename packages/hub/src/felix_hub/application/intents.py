import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, Self

import numpy as np
from numpy.typing import NDArray
from pydantic import JsonValue

from felix_hub.application.arguments import Arguments
from felix_protocol import CommandSpec
from felix_sdk import Embedder

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Intent:
    command: str
    args: JsonValue = None


class IntentMatcher(Protocol):
    """Finds the command a phrase asks for and its arguments, or None if unsure: docs/adr/0012."""

    async def match(self, text: str, language: str) -> Intent | None:
        """`language`: the turn's, which arguments are read in."""
        ...


class SemanticMatcher:
    """The command whose example is nearest in meaning, if near enough and clearly ahead.

    See docs/architecture/intents.md.
    """

    def __init__(
        self,
        embedder: Embedder,
        commands: Sequence[str],
        examples: NDArray[np.float64],
        specs: Mapping[str, CommandSpec],
        arguments: Arguments,
    ):
        self._embedder = embedder
        self._commands = commands
        self._examples = examples
        self._specs = specs
        self._arguments = arguments

    @classmethod
    async def create(
        cls,
        embedder: Embedder,
        specs: Iterable[CommandSpec],
        arguments: Arguments,
        *,
        languages: Collection[str],
    ) -> Self:
        """Embeds every example once, leaving out commands whose arguments no parser reads.

        `languages`: those examples may be in, for `Arguments.masked`.
        """
        readable = {spec.name: spec for spec in specs if arguments.readable(spec)}
        pairs = [(name, example) for name, spec in readable.items() for example in spec.examples]
        vectors = await embedder.embed([arguments.masked(e, languages) for _, e in pairs])
        return cls(embedder, [name for name, _ in pairs], _unit(vectors), readable, arguments)

    async def ranked(self, text: str, language: str) -> list[tuple[str, float]]:
        """Commands by how close their nearest example is to `text`, closest first."""
        if not self._commands:
            return []
        heard = self._arguments.masked(text, [language])
        similarities = self._examples @ _unit(await self._embedder.embed([heard]))[0]
        nearest: dict[str, float] = {}
        for command, similarity in zip(self._commands, similarities.tolist(), strict=True):
            nearest[command] = max(nearest.get(command, -1.0), similarity)
        return sorted(nearest.items(), key=lambda item: item[1], reverse=True)

    async def match(self, text: str, language: str) -> Intent | None:
        ranked = await self.ranked(text, language)
        if not ranked:
            return None
        (command, best), runner_up = ranked[0], ranked[1][1] if len(ranked) > 1 else -1.0
        sure = best >= self._embedder.threshold and best - runner_up >= self._embedder.margin
        log.debug("%r: %s at %.2f, runner-up at %.2f, %s", text, command, best, runner_up, sure)
        if not sure:
            return None
        spec = self._specs[command]
        if spec.args_schema is None:
            return Intent(command)
        # Not the runner-up: the phrase asked for this command, so another would be a wrong action.
        args = self._arguments.read(text, spec, language)
        log.debug("%r: arguments %s", text, args)
        return None if args is None else Intent(command, args)


def _unit(vectors: Sequence[Sequence[float]]) -> NDArray[np.float64]:
    if not vectors:
        return np.empty((0, 0))
    array = np.asarray(vectors, dtype=np.float64)
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    return array / np.where(norms == 0, 1, norms)
