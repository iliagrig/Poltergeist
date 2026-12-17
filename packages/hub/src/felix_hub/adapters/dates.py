"""Dates in a phrase: «девятого мая» → 2027-05-09. See docs/architecture/intents.md#arguments.

dateparser reads months, ordinals, relative days and years. What it misses comes from here:
holidays from each language's word list, weekdays in any case from CLDR's names.
"""

import re
import tomllib
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from importlib.resources.abc import Traversable
from typing import Final

from babel import Locale, UnknownLocaleError
from dateparser.search import search_dates
from pydantic import BaseModel

from felix_hub.adapters.names import Inflection, Names, words

YEARS_AWAY: Final = 100
"""Further off, dateparser has misread the phrase: «до 2027 года» comes back as 4053."""
_YEAR: Final = re.compile(r"\b\d{4}\b")


class _DateWords(BaseModel, extra="forbid", frozen=True):
    holidays: dict[str, tuple[str, ...]] = {}
    """`MM-DD` → its names."""


class _WordList(BaseModel, frozen=True):
    date: _DateWords = _DateWords()
    inflection: Inflection = Inflection()


class Dates:
    """Reads dates against `today`, the home's; a language's word list is `<language>.toml` in
    `directory`, if it has one."""

    def __init__(self, directory: Traversable, *, today: Callable[[], date]) -> None:
        self._today = today
        self._holidays: dict[str, Names[tuple[int, int]]] = {}
        self._inflections: dict[str, Inflection] = {}
        self._weekdays: dict[str, Names[int] | None] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".toml"):
                continue
            language = file.name.removesuffix(".toml")
            try:
                words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8")))
                holidays = {
                    name: _month_day(day)
                    for day, names in words.date.holidays.items()
                    for name in names
                }
            except ValueError as error:
                raise ValueError(f"{file.name}: {error}") from error
            self._inflections[language] = words.inflection
            self._holidays[language] = Names(holidays, words.inflection)

    def read(self, text: str, language: str) -> str | None:
        """ISO 8601, as pydantic reads a `date`; None if the phrase names no date."""
        today = self._today()
        said = words(text)
        holiday = self._holidays[language].find(said) if language in self._holidays else None
        weekday = self._weekday_names(language)
        weekday_said = weekday.find(said) if weekday else None
        if holiday:
            found: date | None = _nearest(today, *holiday)
        elif weekday_said is not None:
            found = today + timedelta(days=(weekday_said - today.weekday() - 1) % 7 + 1)
        else:
            found = _parsed(text, language, today)
        return found.isoformat() if found else None

    def _weekday_names(self, language: str) -> Names[int] | None:
        """CLDR's, as said alone and in a date: «среда», «среду» comes from the endings."""
        if language not in self._weekdays:
            try:
                days = Locale.parse(language).days
            except UnknownLocaleError, ValueError:
                self._weekdays[language] = None
            else:
                names = {
                    name: weekday
                    for context in ("format", "stand-alone")
                    for weekday, name in days[context]["wide"].items()
                }
                inflection = self._inflections.get(language, Inflection())
                self._weekdays[language] = Names(names, inflection)
        return self._weekdays[language]


def _parsed(text: str, language: str, today: date) -> date | None:
    settings = {"PREFER_DATES_FROM": "future", "RELATIVE_BASE": datetime.combine(today, time(12))}
    try:
        found = search_dates(text, languages=[language], settings=settings)
    except ValueError:  # a language dateparser doesn't know
        return None
    if not found:
        return None
    said, when = found[0]
    day = when.date()
    if not _YEAR.search(said) and day == _nearest(
        today + timedelta(days=1), today.month, today.day
    ):
        return today  # preferring the future, dateparser skips today itself
    return day if abs(day.year - today.year) <= YEARS_AWAY else None


def _nearest(today: date, month: int, day: int) -> date | None:
    """This day and month, today or later; None if there's no such day."""
    for year in range(today.year, today.year + 5):  # 02-29 comes within 4
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found >= today:
            return found
    return None


def _month_day(text: str) -> tuple[int, int]:
    month, day = (int(part) for part in text.split("-"))
    if _nearest(date(2028, 1, 1), month, day) is None:
        raise ValueError(f"no day {text}")
    return month, day
