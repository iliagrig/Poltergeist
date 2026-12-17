from collections.abc import Callable, Mapping, Sequence
from datetime import date, timedelta
from importlib.resources.abc import Traversable
from typing import Any, Final, cast
from zoneinfo import ZoneInfo

from babel import Locale
from babel.dates import format_date, format_skeleton, get_timezone_location
from babel.lists import format_list
from fluent.runtime import FluentBundle, FluentResource
from fluent.runtime.types import FluentType
from fluent.syntax import ast

from felix_hub.application.replies import Arg

UNIT_MESSAGES: Final = frozenset({"unit_hour", "unit_minute", "unit_second"})
"""Each pack's words for the units `DURATION` says a duration in."""
DATE_WITH_YEAR: Final = "date_with_year"
"""Each pack's words for a date `DATE` says with its year: «9 мая 2027 года»."""
WITHOUT_YEAR: Final = timedelta(days=182)
"""Within half a year of today, a date needs no year: «до 9 мая» in December."""
NOMINATIVE: Final = "nominative"


class FluentPacks:
    """Language packs in [Fluent](https://projectfluent.org): one `<language>.ftl` each.

    `DURATION($duration, case: "accusative")` says a duration in the pack's `unit_*` messages,
    joined as CLDR joins units: «1 час 30 минут»; a list of them, as CLDR joins a list:
    «4 минуты и 12 минут». `DATE` says a day and month, and the year if it's over half a year off;
    `WEEKDAY`, its weekday, or with `as: "number"` its ISO number for a pack to pick a word by:
    «в среду была», 3. `WHEN`, whether it's `past`, `today` or `future`. `PLACE` names a zone by its
    city, from CLDR: «Токио».
    See docs/architecture/dialog.md#language-packs.
    """

    def __init__(self, directory: Traversable, *, today: Callable[[], date] = date.today) -> None:
        """`today`: the home's."""
        self._today = today
        self._bundles: dict[str, FluentBundle] = {}
        self._messages: dict[str, frozenset[str]] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".ftl"):
                continue
            language = file.name.removesuffix(".ftl")
            resource = FluentResource(file.read_text(encoding="utf-8"))
            if junk := [entry for entry in resource.body if isinstance(entry, ast.Junk)]:
                raise ValueError(f"{file.name}: {junk[0].annotations[0].message}")
            # Isolation marks keep mixed-direction text apart on screens; speech would read them.
            bundle = FluentBundle(
                [language], functions=self._functions(language), use_isolating=False
            )
            bundle.add_resource(resource)
            self._bundles[language] = bundle
            self._messages[language] = frozenset(
                entry.id.name for entry in resource.body if isinstance(entry, ast.Message)
            )

    @property
    def languages(self) -> frozenset[str]:
        return frozenset(self._bundles)

    def messages(self, language: str) -> frozenset[str]:
        return self._messages[language]

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:
        def said(durations: Sequence[timedelta], case: str) -> str:
            words = [self._duration(language, duration, case) for duration in durations]
            return format_list(words, locale=language)

        values = {name: _fluent(value, said) for name, value in args.items()}
        return self._format(language, message, values)

    def _format(self, language: str, message: str, args: Mapping[str, object]) -> str:
        bundle = self._bundles[language]
        pattern = bundle.get_message(message).value
        if pattern is None:
            raise LookupError(f"{language}.ftl: {message} has no value")
        text, errors = bundle.format_pattern(pattern, dict(args))
        if errors:
            raise ExceptionGroup(f"{language}.ftl: can't say {message}", errors)
        return str(text)

    def _functions(self, language: str) -> dict[str, Callable[[Any], FluentType]]:
        def say_date(day: date) -> str:
            said = format_skeleton("MMMMd", day, locale=language)
            if abs(day - self._today()) <= WITHOUT_YEAR:
                return said
            return self._format(language, DATE_WITH_YEAR, {"date": said, "year": str(day.year)})

        def weekday(day: date, **options: object) -> str | int:
            if options.get("as") == "number":
                return day.isoweekday()
            return format_date(day, "EEEE", locale=language)

        def when(day: date) -> str:
            today = self._today()
            return "past" if day < today else "today" if day == today else "future"

        def place(zone: str) -> str:
            return get_timezone_location(zone, locale=language, return_city=True)

        functions = {
            "DURATION": _duration,
            "DATE": say_date,
            "WEEKDAY": weekday,
            "WHEN": when,
            "PLACE": place,
        }
        # fluent.runtime's types ask for FluentType, yet it takes strings and numbers as well.
        return cast("dict[str, Callable[[Any], FluentType]]", functions)

    def _duration(self, language: str, duration: timedelta, case: str) -> str:
        """In whole seconds, without the units that are 0: «1 час 30 минут», «0 секунд»."""
        minutes, seconds = divmod(round(duration.total_seconds()), 60)
        hours, minutes = divmod(minutes, 60)
        units = [("unit_hour", hours), ("unit_minute", minutes), ("unit_second", seconds)]
        parts = [(unit, n) for unit, n in units if n] or [("unit_second", 0)]
        words = [self._format(language, unit, {"n": n, "case": case}) for unit, n in parts]
        return format_list(words, style="unit-narrow", locale=language)


type _Said = Callable[[Sequence[timedelta], str], str]


class _Durations(FluentType):
    """Durations in a message: Fluent itself takes only strings, numbers and dates."""

    def __init__(self, values: Sequence[timedelta], said: _Said, case: str = NOMINATIVE) -> None:
        self.values = values
        self.said = said
        self.case = case

    def format(self, locale: Locale) -> str:  # noqa: ARG002 - the pack's language says it
        return self.said(self.values, self.case)


def _fluent(value: Arg, said: _Said) -> object:
    """In a type Fluent takes: durations wrapped, a zone as its name."""
    match value:
        case ZoneInfo():
            return value.key
        case timedelta():
            return _Durations([value], said)
        case list():
            return _Durations(value, said)
        case _:
            return value


def _duration(durations: object, case: object = NOMINATIVE) -> FluentType:
    if not isinstance(durations, _Durations):
        raise TypeError(f"DURATION takes durations, not {type(durations).__name__}")
    return _Durations(durations.values, durations.said, str(case))
