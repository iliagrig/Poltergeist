from datetime import date
from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.dates import Dates
from felix_hub.adapters.names import Found, Inflection, Names
from felix_hub.adapters.times import Times

THURSDAY = date(2026, 12, 17)
PACKS = files("felix_hub") / "language"
DATES = Dates(PACKS, today=lambda: THURSDAY, times=Times(PACKS))


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("какое сегодня число", "2026-12-17"),
        ("какой день будет послезавтра", "2026-12-19"),
        ("что было вчера", "2026-12-16"),
        ("какое число будет через неделю", "2026-12-24"),
        ("какой день недели будет 9 мая", "2027-05-09"),
        ("какой день недели будет девятого мая", "2027-05-09"),
        ("сколько дней до двадцать пятого декабря", "2026-12-25"),
        ("сколько дней до 17 декабря", "2026-12-17"),
        ("сколько дней до 16 декабря", "2027-12-16"),
        ("какой день недели был 1 января 2026 года", "2026-01-01"),
        ("сколько дней до 29 февраля", "2028-02-29"),
        ("сколько дней до Нового года", "2027-01-01"),
        ("сколько дней осталось до рождества", "2027-01-07"),
        ("сколько дней до пятницы", "2026-12-18"),
        ("до среды", "2026-12-23"),
        ("в четверг", "2026-12-24"),
        ("какая погода сегодня", "2026-12-17"),
        ("какая сейчас погода девятого мая", "2027-05-09"),
        ("до воскресенья", "2026-12-20"),
    ],
)
def test_reads_russian(text: str, day: str) -> None:
    assert DATES.read(text, "ru") == day


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("what's the date today", "2026-12-17"),
        ("what day is May 9th", "2027-05-09"),
        ("how many days until the 4th of July", "2027-07-04"),
        ("what day of the week was January 1, 2026", "2026-01-01"),
        ("how many days until christmas", "2026-12-25"),
        ("how long until new year's eve", "2026-12-31"),
        ("how many days until Friday", "2026-12-18"),
    ],
)
def test_reads_english(text: str, day: str) -> None:
    assert DATES.read(text, "en") == day


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("который час", "ru"),
        ("сколько дней до лета", "ru"),
        ("сколько дней до 2027 года", "ru"),  # dateparser says 4053
        ("what day of the week is it", "en"),
        ("какая сейчас погода", "ru"),
        ("what's the weather now", "en"),
    ],
)
def test_a_phrase_without_a_date_has_none(text: str, language: str) -> None:
    assert DATES.read(text, language) is None


def test_a_language_without_a_word_list_still_has_dateparser_and_cldr(tmp_path: Path) -> None:
    dates = Dates(tmp_path, today=lambda: THURSDAY)
    assert dates.read("bis Freitag", "de") == "2026-12-18"
    assert dates.read("am 9. Mai", "de") == "2027-05-09"


def test_a_holiday_on_a_day_that_doesnt_exist_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "en.toml").write_text('[date.holidays]\n"02-30" = ["never"]\n')
    with pytest.raises(ValueError, match=r"en\.toml"):
        Dates(tmp_path, today=lambda: THURSDAY)


RU = Inflection(drop=frozenset({"а", "я"}), endings=frozenset({"е", "ы", "у"}))  # noqa: RUF001


@pytest.mark.parametrize(
    ("said", "found"),
    [
        ("в Москве", Found("Москва", 2, 8)),
        ("до пятницы!", Found("пятница", 3, 10)),
        ("в нью-йорке", Found("Нью-Йорк", 2, 11)),
        ("в Москворечье", None),
    ],
)
def test_a_names_last_word_matches_in_any_case(said: str, found: Found[str] | None) -> None:
    names = Names({name: name for name in ["Москва", "пятница", "Нью-Йорк"]}, RU)
    assert names.find(said) == found


def test_the_longest_name_wins() -> None:
    names = Names({"York": "England", "New York": "USA"}, Inflection())
    assert names.find("what time is it in New York") == Found("USA", 19, 27)


@pytest.mark.parametrize(
    ("text", "language", "day"),
    [
        ("поставь будильник на 7:30", "ru", None),
        ("разбуди меня в восемь часов", "ru", None),
        ("будильник завтра в 8", "ru", "2026-12-18"),
        ("будильник на 9 мая в 10 утра", "ru", "2027-05-09"),
        ("set an alarm for 7:30", "en", None),
        ("wake me up at 7 am", "en", None),
        ("set an alarm for tomorrow at 8", "en", "2026-12-18"),
    ],
)
def test_a_time_of_day_is_no_date(text: str, language: str, day: str | None) -> None:
    assert DATES.read(text, language) == day
