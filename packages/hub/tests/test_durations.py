from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.durations import Durations

DURATIONS = Durations(files("felix_hub") / "language")


def test_felix_reads_durations_in_every_language_it_speaks() -> None:
    assert DURATIONS.languages == {"en", "ru"}


@pytest.mark.parametrize(
    ("text", "duration"),
    [
        ("поставь таймер на 5 минут", "PT5M"),
        ("таймер на двадцать одну минуту", "PT21M"),
        ("на одну минуту", "PT1M"),
        ("на минутку", "PT1M"),
        ("таймер на час", "PT1H"),
        ("на полчаса", "PT30M"),
        ("на полторы минуты", "PT1M30S"),
        ("на полтора часа", "PT1H30M"),
        ("две с половиной минуты", "PT2M30S"),  # noqa: RUF001 - Russian
        ("час с половиной", "PT1H30M"),  # noqa: RUF001 - Russian
        ("на 1,5 часа", "PT1H30M"),
        ("четверть часа", "PT15M"),
        ("на 1 час 20 минут", "PT1H20M"),
        ("на десять минут и тридцать секунд", "PT10M30S"),
        ("час двадцать", "PT1H20M"),
        ("2 минуты 30", "PT2M30S"),
        ("таймер на 90 секунд", "PT1M30S"),
        ("5мин", "PT5M"),
    ],
)
def test_reads_russian(text: str, duration: str) -> None:
    assert DURATIONS.read(text, "ru") == duration


@pytest.mark.parametrize(
    ("text", "duration"),
    [
        ("set a timer for 5 minutes", "PT5M"),
        ("set a 10 minute timer", "PT10M"),
        ("timer for twenty five minutes", "PT25M"),
        ("one second", "PT1S"),  # number-parser alone reads "second" as 2
        ("for an hour", "PT1H"),
        ("half an hour", "PT30M"),
        ("a minute and a half", "PT1M30S"),
        ("an hour and a half", "PT1H30M"),
        ("two and a half hours", "PT2H30M"),
        ("a quarter of an hour", "PT15M"),
        ("an hour, half a minute", "PT1H30S"),
        ("one hour and twenty minutes", "PT1H20M"),
    ],
)
def test_reads_english(text: str, duration: str) -> None:
    assert DURATIONS.read(text, "en") == duration


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("поставь таймер", "ru"),
        ("таймер на 5", "ru"),  # 5 what
        ("на 0 минут", "ru"),
        ("set a timer for 5 minutes", "ru"),  # each language its own words
        ("5 Minuten", "de"),  # no word list
    ],
)
def test_no_duration_is_none(text: str, language: str) -> None:
    assert DURATIONS.read(text, language) is None


def test_a_broken_word_list_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "en.toml").write_text('[duration.units]\nweek = ["week"]\n')
    with pytest.raises(ValueError, match=r"en\.toml"):
        Durations(tmp_path)
