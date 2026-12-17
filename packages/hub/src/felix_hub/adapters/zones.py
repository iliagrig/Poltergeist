"""Time zones in a phrase: «в Токио», «в Японии» → Asia/Tokyo. See
docs/architecture/intents.md#arguments.

Names come from CLDR, through babel, in every language: the city each zone is named for, and
countries with one zone or a primary one. Case forms come from the language's word list.
"""

import tomllib
from collections.abc import Mapping
from importlib.resources.abc import Traversable
from typing import Final

from babel import Locale, UnknownLocaleError
from babel.core import get_global
from babel.dates import get_timezone_location
from pydantic import BaseModel

from felix_hub.adapters.names import Found, Inflection, Names

PRIMARY_ZONES: Final = {
    "CL": "America/Santiago",
    "CN": "Asia/Shanghai",
    "DE": "Europe/Berlin",
    "EC": "America/Guayaquil",
    "ES": "Europe/Madrid",
    "MH": "Pacific/Majuro",
    "MY": "Asia/Kuala_Lumpur",
    "NZ": "Pacific/Auckland",
    "PT": "Europe/Lisbon",
    "UA": "Europe/Kyiv",
    "UZ": "Asia/Tashkent",
}
"""CLDR's primaryZones, which babel doesn't ship: the zone a country with several goes by."""
UNASKED: Final = ("Antarctica/", "Etc/")
"""Zones nobody asks the time in, whose names are words too: Antarctica's «Восток»."""


class _WordList(BaseModel, frozen=True):
    inflection: Inflection = Inflection()


class Zones:
    """Reads zones in any language CLDR names places in; a language's word list, `<language>.toml`
    in `directory`, says how its names change with their case."""

    def __init__(self, directory: Traversable) -> None:
        self._inflections: dict[str, Inflection] = {}
        for file in directory.iterdir():
            if file.name.endswith(".toml"):
                try:
                    words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8")))
                except ValueError as error:
                    raise ValueError(f"{file.name}: {error}") from error
                self._inflections[file.name.removesuffix(".toml")] = words.inflection
        self._names: dict[str, Names[str] | None] = {}

    def read(self, text: str, language: str) -> str | None:
        """The zone's IANA name, as pydantic reads a `ZoneInfo`; None if the phrase names none."""
        found = self._find(text, language)
        return found.value if found else None

    def where(self, text: str, language: str) -> tuple[int, int] | None:
        """Where the place is said, for the matcher to hear it as X."""
        found = self._find(text, language)
        return (found.start, found.end) if found else None

    def _find(self, text: str, language: str) -> Found[str] | None:
        if language not in self._names:
            self._names[language] = self._index(language)
        names = self._names[language]
        return names.find(text) if names else None

    def _index(self, language: str) -> Names[str] | None:
        try:
            locale = Locale.parse(language)
        except UnknownLocaleError, ValueError:
            return None
        territory_zones: Mapping[str, list[str]] = get_global("territory_zones")
        countries = {
            locale.territories[country]: zones[0] if len(zones) == 1 else PRIMARY_ZONES[country]
            for country, zones in territory_zones.items()
            if (len(zones) == 1 or country in PRIMARY_ZONES) and country in locale.territories
        }
        cities = {
            get_timezone_location(zone, locale=locale, return_city=True): zone
            for zones in territory_zones.values()
            for zone in zones
            if not zone.startswith(UNASKED)
        }
        return Names(countries | cities, self._inflections.get(language, Inflection()))
