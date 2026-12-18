"""Times of day in a phrase: «в половине восьмого» → 07:30. See docs/architecture/intents.md.

Numbers in words come from number-parser; the rest, from each language's word list beside its pack.
An hour from 1 to 12 said without «утра» or «вечера» may be in either half of the day: it comes as
said, 12 for midnight or noon, and `TwelveHours` tells the command so.
"""

import re
import tomllib
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import time
from functools import cache
from importlib.resources.abc import Traversable
from typing import Final, Literal

from babel import Locale, UnknownLocaleError
from number_parser import parse as digits
from number_parser import parse_number
from pydantic import BaseModel

from felix_hub.adapters.durations import NUMBER_WORDS

_TOKENS: Final = re.compile(r"(\d{1,2}):(\d{2})|\d+|[^\W\d_]+(?:['\u2019.][^\W\d_]+)*\.?")
_DROPPED: Final = str.maketrans("", "", ".'\N{RIGHT SINGLE QUOTATION MARK}")
"""From words before matching: "a.m." is "am", "o'clock" "oclock"."""
MINUTES_TO: Final = 30
"""«без десяти восемь» says up to half an hour before."""
NOON: Final = 12

type _Phrases = frozenset[tuple[str, ...]]
type _Half = Literal["am", "pm", "afternoon", "night"]


class _TimeWords(BaseModel, extra="forbid", frozen=True):
    at: tuple[str, ...] = ()
    hour: tuple[str, ...] = ()
    minute: tuple[str, ...] = ()
    am: tuple[str, ...] = ()
    pm: tuple[str, ...] = ()
    afternoon: tuple[str, ...] = ()
    night: tuple[str, ...] = ()
    noon: tuple[str, ...] = ()
    midnight: tuple[str, ...] = ()
    half_next: tuple[str, ...] = ()
    quarter_next: tuple[str, ...] = ()
    quarter_to: tuple[str, ...] = ()
    minutes_to: tuple[str, ...] = ()
    half_past: tuple[str, ...] = ()
    quarter_past: tuple[str, ...] = ()
    not_after: tuple[str, ...] = ()
    not_before: tuple[str, ...] = ()
    ordinals: dict[int, tuple[str, ...]] = {}


class _WordList(BaseModel, frozen=True):
    time: _TimeWords | None = None


@dataclass(frozen=True)
class _Words:
    """A language's word list, each entry as the words it's said in, normalized."""

    phrases: dict[str, _Phrases]
    ordinals: dict[str, int]
    not_before: frozenset[str]


@dataclass(frozen=True)
class _Token:
    word: str
    """Normalized; empty for a number."""
    start: int
    end: int
    number: int | None = None
    clock: tuple[int, int] | None = None
    """«7:30» as said in digits."""


@dataclass(frozen=True)
class Said:
    """A time of day as said, and where."""

    at: time
    twelve_hour: bool
    """1 to 12, no «утра» or «вечера»: `at` may be 12 hours off."""
    start: int
    end: int


@dataclass(frozen=True)
class _Found:
    hour: int
    minute: int
    end: int
    """The next token's index."""
    definite: bool = False
    """Said on a 24-hour clock: «19:00», «в полдень»."""
    needs_half: bool = False
    """A bare number is a time only after «в» or with «утра»: «засеки 3» isn't."""


class Times:
    """Reads times of day in the languages with `[time]` in their word list: `<language>.toml` in
    `directory`."""

    def __init__(self, directory: Traversable) -> None:
        self._words: dict[str, _Words] = {}
        for file in directory.iterdir():
            if not file.name.endswith(".toml"):
                continue
            language = file.name.removesuffix(".toml")
            try:
                words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8"))).time
            except ValueError as error:
                raise ValueError(f"{file.name}: {error}") from error
            if words is not None:
                self._words[language] = _compiled(words, language)

    @property
    def languages(self) -> frozenset[str]:
        return frozenset(self._words)

    def read(self, text: str, language: str) -> str | None:
        """ISO 8601, as pydantic reads a `time`; None if the phrase names no time of day."""
        said = self.said(text, language)
        return said[0].at.isoformat() if said else None

    def said(self, text: str, language: str) -> list[Said]:
        """Every time of day in `text`, in order."""
        words = self._words.get(language)
        if words is None:
            return []
        tokens = list(_tokens(text, language))
        found: list[Said] = []
        at = 0
        while at < len(tokens):
            after = at > 0 and (tokens[at - 1].word,) in words.phrases["not_after"]
            if not after and (said := _said(tokens, at, words)):
                found.append(said[0])
                at = said[1]
            else:
                at += 1
        return found

    def spans(self, text: str, language: str) -> Sequence[tuple[int, int]]:
        """Where each time of day is said: `text[start:end]`."""
        return [(said.start, said.end) for said in self.said(text, language)]


class TwelveHours:
    """For a `TwelveHour` argument: whether the phrase's time of day may be in either half."""

    def __init__(self, times: Times) -> None:
        self._times = times

    def read(self, text: str, language: str) -> bool | None:
        said = self._times.said(text, language)
        return True if said and said[0].twelve_hour else None


def _compiled(words: _TimeWords, language: str) -> _Words:
    listed = words.model_dump(exclude={"ordinals"})
    phrases = {
        name: frozenset(_phrase(entry) for entry in entries) for name, entries in listed.items()
    }
    ordinals = {_norm(word): hour for hour, said in words.ordinals.items() for word in said}
    return _Words(phrases, ordinals, frozenset(map(_norm, words.not_before)) | _months(language))


def _months(language: str) -> frozenset[str]:
    """CLDR's month names, which follow a day's number: «9 мая»."""
    try:
        months = Locale.parse(language).months
    except UnknownLocaleError, ValueError:
        return frozenset()
    return frozenset(
        _norm(name)
        for context in ("format", "stand-alone")
        for width in ("wide", "abbreviated")
        for name in months[context][width].values()
    )


def _phrase(entry: str) -> tuple[str, ...]:
    return tuple(_norm(word) for word in entry.split())


def _norm(word: str) -> str:
    return word.lower().replace("ё", "е").translate(_DROPPED)  # noqa: RUF001 - Russian


def _tokens(text: str, language: str) -> Iterator[_Token]:
    """Words, numbers and clock times; numbers in words become numbers, «шесть тридцать» two."""
    spelled: list[tuple[str, int, int]] = []

    def numbers() -> Iterator[_Token]:
        if spelled:
            said = digits(" ".join(word for word, _, _ in spelled), language=language)
            start, end = spelled[0][1], spelled[-1][2]
            for number in said.split():
                if number.isdigit():
                    yield _Token("", start, end, number=int(number))
            spelled.clear()

    for match in _TOKENS.finditer(text):
        start, end = match.span()
        if match[1]:
            yield from numbers()
            yield _Token("", start, end, clock=(int(match[1]), int(match[2])))
        elif match[0].isdigit():
            yield from numbers()
            yield _Token("", start, end, number=int(match[0]))
        elif language in NUMBER_WORDS and _spelled(word := _norm(match[0]), language):
            spelled.append((word, start, end))
        else:
            yield from numbers()
            yield _Token(_norm(match[0]), start, end)
    yield from numbers()


@cache
def _spelled(word: str, language: str) -> bool:
    return parse_number(word, language=language) is not None


def _said(tokens: Sequence[_Token], at: int, words: _Words) -> tuple[Said, int] | None:
    """The time of day said from `tokens[at]` on, and the next token's index."""
    after_at = _phrase_end(tokens, at, words.phrases["at"])
    start = at if after_at is None else after_at
    patterns = (_noon, _half_next, _quarter_next, _quarter_to, _minutes_to, _past, _clock, _plain)
    for pattern in patterns:
        if found := pattern(tokens, start, words, after_at is not None):
            break
    else:
        return None
    half, end = _half(tokens, found.end, words, after_at is not None)
    if found.needs_half and half is None:
        return None
    hour, definite = found.hour, found.definite or half is not None
    if half is not None:
        hour = _in_half(hour, half)
    if hour == 24 or (not definite and hour == 0):  # noqa: PLR2004 - midnight
        hour = 0 if definite else NOON
    if not 0 <= hour <= 23 or not 0 <= found.minute <= 59:  # noqa: PLR2004 - a clock's
        return None
    twelve_hour = not definite and 1 <= hour <= NOON
    said = Said(time(hour, found.minute), twelve_hour, tokens[at].start, tokens[end - 1].end)
    return said, end


def _noon(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    if (end := _phrase_end(tokens, at, words.phrases["noon"])) is not None:
        return _Found(NOON, 0, end, definite=True)
    if (end := _phrase_end(tokens, at, words.phrases["midnight"])) is not None:
        return _Found(0, 0, end, definite=True)
    return None


def _half_next(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    """«половина восьмого», «полвосьмого»: half an hour before the one named."""
    halves = words.phrases["half_next"]
    if (end := _phrase_end(tokens, at, halves)) is not None and (
        hour := _ordinal(tokens, end, words)
    ):
        return _Found(hour - 1, 30, end + 1)
    if at < len(tokens):
        word = tokens[at].word
        for half, *more in halves:
            glued = not more and word.startswith(half)
            if glued and (hour := words.ordinals.get(word[len(half) :])):
                return _Found(hour - 1, 30, at + 1)
    return None


def _quarter_next(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    """«четверть восьмого»: 7:15."""
    end = _phrase_end(tokens, at, words.phrases["quarter_next"])
    if end is not None and (hour := _ordinal(tokens, end, words)):
        return _Found(hour - 1, 15, end + 1)
    return None


def _quarter_to(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    """«без четверти восемь», "quarter to eight": 7:45."""
    end = _phrase_end(tokens, at, words.phrases["quarter_to"])
    if end is not None and (hour := _number(tokens, end)) is not None:
        return _Found(hour - 1, 45, end + 1)
    return None


def _minutes_to(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    """«без десяти восемь»: 7:50."""
    end = _phrase_end(tokens, at, words.phrases["minutes_to"])
    if end is None or (minutes := _number(tokens, end)) is None or not 0 < minutes <= MINUTES_TO:
        return None
    end += 1
    end = _phrase_end(tokens, end, words.phrases["minute"]) or end
    if (hour := _number(tokens, end)) is None:
        return None
    end = _phrase_end(tokens, end + 1, words.phrases["hour"]) or end + 1
    return _Found(hour - 1, 60 - minutes, end)


def _past(tokens: Sequence[_Token], at: int, words: _Words, _: bool) -> _Found | None:
    """ "half past six", "quarter past six"."""
    for name, minute in (("half_past", 30), ("quarter_past", 15)):
        end = _phrase_end(tokens, at, words.phrases[name])
        if end is not None and (hour := _number(tokens, end)) is not None:
            return _Found(hour, minute, end + 1)
    return None


def _clock(tokens: Sequence[_Token], at: int, words: _Words, after_at: bool) -> _Found | None:
    """«в 7:30»; «в час», which is 1:00."""
    if at >= len(tokens):
        return None
    if clock := tokens[at].clock:
        return _Found(*clock, at + 1, definite=_on_24_hours(clock[0]))
    if after_at and (tokens[at].word,) in words.phrases["hour"]:
        return _Found(1, 0, at + 1)
    return None


def _plain(tokens: Sequence[_Token], at: int, words: _Words, after_at: bool) -> _Found | None:
    """«в 7», «в семь часов тридцать минут», «в шесть тридцать»."""
    token = tokens[at] if at < len(tokens) else None
    if token is None or token.number is None:
        return None
    end = at + 1
    hours = _phrase_end(tokens, end, words.phrases["hour"])
    if hours is None and _phrase_end(tokens, end, words.phrases["minute"]) is not None:
        return None  # «на 5 минут» is a duration
    if hours is None and end < len(tokens) and tokens[end].word in words.not_before:
        return None  # «на 9 мая», «в 10 степени»
    end = end if hours is None else hours
    minute = 0
    if (said := _number(tokens, end)) is not None and said < 60:  # noqa: PLR2004 - an hour's
        minute = said
        end = _phrase_end(tokens, end + 1, words.phrases["minute"]) or end + 1
    hour = token.number
    return _Found(
        hour, minute, end, definite=_on_24_hours(hour), needs_half=not after_at and hours is None
    )


def _half(
    tokens: Sequence[_Token], at: int, words: _Words, after_at: bool
) -> tuple[_Half | None, int]:
    """«утра», «вечера» after the time, and the next token's index."""
    halves: tuple[_Half, ...] = ("am", "pm", "night", "afternoon")
    for half in halves:
        if half == "afternoon" and not after_at:
            continue
        if (end := _phrase_end(tokens, at, words.phrases[half])) is not None:
            return half, end
    return None, at


def _in_half(hour: int, half: _Half) -> int:
    """On a 24-hour clock: «12 ночи» is 0, «11 ночи» 23, «2 ночи» 2."""
    if hour > NOON:
        return hour
    match half:
        case "am":
            return 0 if hour == NOON else hour
        case "pm" | "afternoon":
            return hour if hour == NOON else hour + 12
        case "night":
            return 0 if hour == NOON else hour + 12 if hour >= 6 else hour  # noqa: PLR2004 - evening


def _on_24_hours(hour: int) -> bool:
    return hour == 0 or hour > NOON


def _phrase_end(tokens: Sequence[_Token], at: int, phrases: _Phrases) -> int | None:
    """The index after the longest of `phrases` said at `tokens[at]`; None if none is."""
    ends = [
        at + len(phrase)
        for phrase in phrases
        if tuple(token.word for token in tokens[at : at + len(phrase)]) == phrase
    ]
    return max(ends, default=None)


def _number(tokens: Sequence[_Token], at: int) -> int | None:
    return tokens[at].number if at < len(tokens) else None


def _ordinal(tokens: Sequence[_Token], at: int, words: _Words) -> int | None:
    return words.ordinals.get(tokens[at].word) if at < len(tokens) else None
