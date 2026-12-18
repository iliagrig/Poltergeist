from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.times import Times, TwelveHours

TIMES = Times(files("felix_hub") / "language")
TWELVE_HOURS = TwelveHours(TIMES)


def test_felix_reads_times_in_every_language_it_speaks() -> None:
    assert TIMES.languages == {"en", "ru"}


@pytest.mark.parametrize(
    ("text", "at", "twelve_hour"),
    [
        ("разбуди меня в 7 утра", "07:00:00", None),
        ("будильник в 7 вечера", "19:00:00", None),
        ("будильник на семь", "07:00:00", True),
        ("поставь будильник на 7:30", "07:30:00", True),
        ("будильник на 19:00", "19:00:00", None),
        ("разбуди меня в восемь часов", "08:00:00", True),
        ("будильник на 7 часов 30 минут", "07:30:00", True),
        ("разбуди в пятницу в шесть тридцать", "06:30:00", True),
        ("разбуди в двадцать три пятьдесят девять", "23:59:00", None),
        ("разбуди в половине восьмого", "07:30:00", True),
        ("будильник на полвосьмого", "07:30:00", True),
        ("отмени будильник на половину седьмого", "06:30:00", True),
        ("в четверть восьмого", "07:15:00", True),
        ("без четверти восемь", "07:45:00", True),
        ("будильник без пятнадцати семь", "06:45:00", True),
        ("в половине первого ночи", "00:30:00", None),
        ("в 2 дня", "14:00:00", None),
        ("в 11 ночи", "23:00:00", None),
        ("в час ночи", "01:00:00", None),
        ("в 12", "12:00:00", True),
        ("в полдень", "12:00:00", None),
        ("в полночь", "00:00:00", None),
        ("будильник на 9 мая в 10 утра", "10:00:00", None),
    ],
)
def test_reads_russian(text: str, at: str, twelve_hour: bool | None) -> None:
    assert (TIMES.read(text, "ru"), TWELVE_HOURS.read(text, "ru")) == (at, twelve_hour)


@pytest.mark.parametrize(
    ("text", "at", "twelve_hour"),
    [
        ("wake me up at 7 am", "07:00:00", None),
        ("at 11 p.m.", "23:00:00", None),
        ("set an alarm for 7:30", "07:30:00", True),
        ("set an alarm for 7 o'clock", "07:00:00", True),
        ("alarm at half past seven", "07:30:00", True),
        ("a quarter to eight", "07:45:00", True),
        ("wake me at six thirty in the morning", "06:30:00", None),
        ("at 7 in the evening", "19:00:00", None),
        ("at noon", "12:00:00", None),
    ],
)
def test_reads_english(text: str, at: str, twelve_hour: bool | None) -> None:
    assert (TIMES.read(text, "en"), TWELVE_HOURS.read(text, "en")) == (at, twelve_hour)


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("поставь таймер на 5 минут", "ru"),  # a duration
        ("засеки 3 минуты", "ru"),
        ("таймер на полтора часа", "ru"),
        ("какая погода через 8 часов", "ru"),
        ("через 3 дня", "ru"),
        ("какой день недели 9 мая", "ru"),
        ("2 в 10 степени", "ru"),
        ("какие будильники стоят", "ru"),
        ("set a timer for 5 minutes", "en"),
        ("in 3 hours", "en"),
        ("в 7 утра", "de"),  # no word list
    ],
)
def test_no_time_is_none(text: str, language: str) -> None:
    assert TIMES.read(text, language) is None
    assert TWELVE_HOURS.read(text, language) is None


def test_spans_are_where_each_time_is_said() -> None:
    text = "будильник на 9 мая в 10 утра и в половине восьмого"
    assert [text[start:end] for start, end in TIMES.spans(text, "ru")] == [
        "в 10 утра",
        "в половине восьмого",
    ]


def test_a_broken_word_list_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "xx.toml").write_text('[time]\nnoon = "полдень"\n', "utf-8")
    with pytest.raises(ValueError, match=r"xx\.toml"):
        Times(tmp_path)
