"""Durations in a phrase: «на полтора часа» → PT1H30M. See docs/architecture/intents.md#arguments.

Units and fractions come from each language's word list beside its pack; numbers in words, from
number-parser.
"""

import re
import tomllib
from collections.abc import Iterator
from datetime import timedelta
from importlib.resources.abc import Traversable
from typing import Final, Literal

from number_parser import parse as digits
from pydantic import BaseModel, TypeAdapter

UNITS: Final = {"second": 1, "minute": 60, "hour": 3600}
"""Seconds in each unit a word list names."""
NUMBER_WORDS: Final = frozenset({"en", "es", "hi", "ru", "uk"})
"""The languages number-parser reads numbers in words in; digits work in any."""

_WORDS: Final = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+")
_iso: Final = TypeAdapter(timedelta)

type _Token = tuple[Literal["number", "fraction", "unit", "other"], float, str]


class _DurationWords(BaseModel, extra="forbid", frozen=True):
    units: dict[Literal["second", "minute", "hour"], tuple[str, ...]]
    fractions: dict[float, tuple[str, ...]] = {}


class _WordList(BaseModel, frozen=True):
    duration: _DurationWords


class Durations:
    """Reads durations in the languages with a word list: `<language>.toml` in `directory`."""

    def __init__(self, directory: Traversable) -> None:
        self._units: dict[str, dict[str, float]] = {}
        self._fractions: dict[str, dict[str, float]] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".toml"):
                continue
            language = file.name.removesuffix(".toml")
            try:
                words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8"))).duration
            except ValueError as error:
                raise ValueError(f"{file.name}: {error}") from error
            self._units[language] = {
                word: UNITS[unit] for unit, spelled in words.units.items() for word in spelled
            }
            self._fractions[language] = {
                word: value for value, spelled in words.fractions.items() for word in spelled
            }

    @property
    def languages(self) -> frozenset[str]:
        return frozenset(self._units)

    def read(self, text: str, language: str) -> str | None:
        """ISO 8601, as pydantic reads a `timedelta`; None if the phrase names no duration."""
        if language not in self._units:
            return None
        seconds = round(_seconds(list(self._tokens(text.lower(), language))))
        return _iso.dump_python(timedelta(seconds=seconds), mode="json") if seconds > 0 else None

    def _tokens(self, text: str, language: str) -> Iterator[_Token]:
        """Numbers in words become digits. Units never reach number-parser: it reads "second"
        as 2."""
        other: list[str] = []
        for word in self._split(text, language):
            kind = self._kind(word, language)
            if kind[0] == "other":
                other.append(word)
                continue
            yield from self._numbers(other, language)
            other = []
            yield kind
        yield from self._numbers(other, language)

    def _split(self, text: str, language: str) -> Iterator[str]:
        """Words, with a fraction glued to its unit parted: «полчаса» → «пол», «часа»."""
        units, fractions = self._units[language], self._fractions[language]
        for word in _WORDS.findall(text):
            glued = (f for f in fractions if word.startswith(f) and word[len(f) :] in units)
            if word not in units and (fraction := next(glued, None)):
                yield from (fraction, word[len(fraction) :])
            else:
                yield word

    def _kind(self, word: str, language: str) -> _Token:
        if word[0].isdigit():
            return ("number", float(word.replace(",", ".")), word)
        if word in (units := self._units[language]):
            return ("unit", units[word], word)
        if word in (fractions := self._fractions[language]):
            return ("fraction", fractions[word], word)
        return ("other", 0, word)

    def _numbers(self, words: list[str], language: str) -> Iterator[_Token]:
        if not words:
            return
        text = digits(" ".join(words), language=language) if language in NUMBER_WORDS else ""
        for word in _WORDS.findall(text or " ".join(words)):
            yield self._kind(word, language) if word[0].isdigit() else ("other", 0, word)


def _seconds(tokens: list[_Token]) -> float:
    """«1 час 20 минут», «полтора часа», «two and a half hours», «час двадцать»."""
    total, number, last_unit = 0.0, None, None
    for at, (kind, value, _) in enumerate(tokens):
        if kind == "number":
            number = value
        elif kind == "unit":
            total += value * (1 if number is None else number)
            number, last_unit = None, value
        elif kind == "fraction" and number is not None:  # «two and a half hours»
            number += value
        elif kind == "fraction" and last_unit and not _unit_follows(tokens[at + 1 :]):
            total += value * last_unit  # «an hour and a half»
        elif kind == "fraction":  # «полчаса», «half an hour»
            number = value
    if number is not None and last_unit and last_unit > 1:  # «час двадцать»: the next unit down
        total += number * last_unit / 60
    return total


def _unit_follows(tokens: list[_Token]) -> bool:
    """Whether the next number or unit is a unit: «half a minute», not «and a half»."""
    return next((kind for kind, _, _ in tokens if kind in {"number", "unit"}), None) == "unit"
