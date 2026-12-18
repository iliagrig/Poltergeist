"""The weekdays a phrase repeats on: «по будням» → Monday to Friday.

See docs/architecture/intents.md#arguments. Groups and days come from each language's word list;
a day named after «и» or "and" from CLDR's names too: "every Monday and Wednesday".
"""

import re
import tomllib
from collections.abc import Iterator
from importlib.resources.abc import Traversable
from typing import Final

from babel import Locale, UnknownLocaleError
from pydantic import BaseModel, JsonValue

from felix_protocol import WEEKDAYS, Weekday

_WORDS: Final = re.compile(r"[^\W\d_]+")
GROUPS: Final[dict[str, tuple[Weekday, ...]]] = {
    "every": WEEKDAYS,
    "workdays": WEEKDAYS[:5],
    "weekend": WEEKDAYS[5:],
    **{day: (day,) for day in WEEKDAYS},
}


class _WordList(BaseModel, frozen=True):
    weekdays: dict[str, tuple[str, ...]] | None = None


class Weekdays:
    """Reads repeating weekdays in the languages with `[weekdays]` in their word list:
    `<language>.toml` in `directory`."""

    def __init__(self, directory: Traversable) -> None:
        self._phrases: dict[str, dict[tuple[str, ...], tuple[Weekday, ...]]] = {}
        self._and: dict[str, frozenset[str]] = {}
        self._names: dict[str, dict[str, Weekday]] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".toml"):
                continue
            language = file.name.removesuffix(".toml")
            try:
                words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8"))).weekdays
                if words is None:
                    continue
                if unknown := words.keys() - GROUPS.keys() - {"and"}:
                    raise ValueError(f"[weekdays] has no group {min(unknown)!r}")
            except ValueError as error:
                raise ValueError(f"{file.name}: {error}") from error
            self._phrases[language] = {
                _said(entry): GROUPS[group]
                for group, entries in words.items()
                if group != "and"
                for entry in entries
            }
            self._and[language] = frozenset(_norm(word) for word in words.get("and", ()))
            self._names[language] = _names(language, self._phrases[language])

    @property
    def languages(self) -> frozenset[str]:
        return frozenset(self._phrases)

    def read(self, text: str, language: str) -> list[JsonValue] | None:
        """The days, Monday first; None if the phrase names no repeat."""
        days = set(self._days(text, language))
        return list[JsonValue](sorted(days, key=WEEKDAYS.index)) if days else None

    def _days(self, text: str, language: str) -> Iterator[Weekday]:
        if (phrases := self._phrases.get(language)) is None:
            return
        words = [_norm(word) for word in _WORDS.findall(text)]
        at, after_day = 0, False
        while at < len(words):
            named = at + 1 < len(words) and self._names[language].get(words[at + 1])
            if after_day and words[at] in self._and[language] and named:
                yield named
                at += 2
                continue
            said = [phrase for phrase in phrases if tuple(words[at : at + len(phrase)]) == phrase]
            if not said:
                at, after_day = at + 1, False
                continue
            longest = max(said, key=len)
            yield from phrases[longest]
            at += len(longest)
            after_day = len(phrases[longest]) == 1


def _names(
    language: str, phrases: dict[tuple[str, ...], tuple[Weekday, ...]]
) -> dict[str, Weekday]:
    """A day's name, as said after «и»: CLDR's, and the word list's one-word forms."""
    names = {
        phrase[0]: days[0] for phrase, days in phrases.items() if len(phrase) == len(days) == 1
    }
    try:
        cldr = Locale.parse(language).days
    except UnknownLocaleError, ValueError:
        return names
    for context in ("format", "stand-alone"):
        for number, name in cldr[context]["wide"].items():
            names.setdefault(_norm(name), WEEKDAYS[number])
    return names


def _said(entry: str) -> tuple[str, ...]:
    return tuple(_norm(word) for word in _WORDS.findall(entry))


def _norm(word: str) -> str:
    return word.lower().replace("ё", "е")  # noqa: RUF001 - Russian
