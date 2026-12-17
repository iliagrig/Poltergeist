"""Names found in a phrase in any case: «до пятницы», «в Нью-Йорке». See
docs/architecture/intents.md#arguments.
"""

import re
from collections.abc import Mapping
from typing import Final, NamedTuple

from pydantic import BaseModel

_WORDS: Final = re.compile(r"[^\W\d_]+(?:[-'\u2019][^\W\d_]+)*")
SHORTEST_STEM: Final = 3
"""Shorter stems would let a name's case forms match other words."""


class Inflection(BaseModel, extra="forbid", frozen=True):
    """How a language's names change with their case: the name less a `drop` letter, plus one of
    the `endings`. None for a language whose names don't change."""

    drop: frozenset[str] = frozenset()
    endings: frozenset[str] = frozenset()


def words(text: str) -> list[str]:
    """Lowercase, «ё» without its dots, hyphenated names kept whole."""
    return [_word(word) for word in _WORDS.findall(text)]


def _word(said: str) -> str:
    return said.casefold().replace("ё", "\u0435")


class Found[T](NamedTuple):
    value: T
    start: int
    """Where in the phrase the name is said: `text[start:end]`."""
    end: int


class Names[T]:
    """Finds names in a phrase, the longest first; a name's last word may be in any case."""

    def __init__(self, names: Mapping[str, T], inflection: Inflection) -> None:
        self._names = sorted(
            ((words(name), value) for name, value in names.items()), key=lambda n: -len(n[0])
        )
        self._inflection = inflection

    def find(self, text: str) -> Found[T] | None:
        spans = list(_WORDS.finditer(text))
        said = [_word(span.group()) for span in spans]
        for name, value in self._names:
            size = len(name)
            for start in range(len(said) - size + 1):
                *exact, last = said[start : start + size]
                if exact == name[:-1] and self._forms(last, name[-1]):
                    return Found(value, spans[start].start(), spans[start + size - 1].end())
        return None

    def _forms(self, said: str, name: str) -> bool:
        if said == name:
            return True
        stem = name[:-1] if name[-1:] in self._inflection.drop else name
        rest = said.removeprefix(stem)
        return len(stem) >= SHORTEST_STEM and rest != said and rest in self._inflection.endings
