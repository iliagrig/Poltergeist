import re
from collections.abc import Iterable

from poltergeist_hub.application.intents import Intent
from poltergeist_protocol import CommandSpec


class ExactMatcher:
    """Matches a phrase only if it equals an example, ignoring case and punctuation.

    The walking skeleton's matcher; matching by meaning replaces it (docs/adr/0012).
    """

    def __init__(self, specs: Iterable[CommandSpec]) -> None:
        self._commands: dict[str, str] = {}
        for spec in specs:
            for example in spec.examples:
                phrase = _normalize(example)
                if self._commands.setdefault(phrase, spec.name) != spec.name:
                    raise ValueError(f"{self._commands[phrase]} and {spec.name} share {example!r}")

    async def match(self, text: str) -> Intent | None:
        command = self._commands.get(_normalize(text))
        return Intent(command) if command else None


# "what's" and "whats" are the same phrase, typed or curly.
_APOSTROPHES = str.maketrans("", "", "'\N{RIGHT SINGLE QUOTATION MARK}")


def _normalize(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold().translate(_APOSTROPHES)))
