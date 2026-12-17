from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from importlib.resources.abc import Traversable
from typing import Final

from babel import Locale
from babel.lists import format_list
from fluent.runtime import FluentBundle, FluentResource
from fluent.runtime.types import FluentType
from fluent.syntax import ast

from felix_hub.application.replies import Arg

UNIT_MESSAGES: Final = frozenset({"unit_hour", "unit_minute", "unit_second"})
"""Each pack's words for the units `DURATION` says a duration in."""
NOMINATIVE: Final = "nominative"


class FluentPacks:
    """Language packs in [Fluent](https://projectfluent.org): one `<language>.ftl` each.

    `DURATION($duration, case: "accusative")` says a duration in the pack's `unit_*` messages,
    joined as CLDR joins units: «1 час 30 минут»; a list of them, as CLDR joins a list:
    «4 минуты и 12 минут». See docs/architecture/dialog.md#language-packs.
    """

    def __init__(self, directory: Traversable) -> None:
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
                [language], functions={"DURATION": _duration}, use_isolating=False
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

        values = {name: _durations(value, said) for name, value in args.items()}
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


def _durations(value: Arg, said: _Said) -> object:
    match value:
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
