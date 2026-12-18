from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.weekdays import Weekdays

WEEKDAYS = Weekdays(files("felix_hub") / "language")
WORKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday"]
EVERY_DAY = [*WORKDAYS, "saturday", "sunday"]


def test_felix_reads_weekdays_in_every_language_it_speaks() -> None:
    assert WEEKDAYS.languages == {"en", "ru"}


@pytest.mark.parametrize(
    ("text", "language", "days"),
    [
        ("будильник по будням на 6:30", "ru", WORKDAYS),
        ("будильник каждый день в 8", "ru", EVERY_DAY),
        ("по выходным в 10", "ru", ["saturday", "sunday"]),
        ("по понедельникам и средам в 7", "ru", ["monday", "wednesday"]),
        ("каждую пятницу в 9", "ru", ["friday"]),
        ("alarm every weekday at 6:30", "en", WORKDAYS),
        ("daily at 7", "en", EVERY_DAY),
        ("every Monday and Wednesday at 7", "en", ["monday", "wednesday"]),
        ("on mondays, wednesdays and fridays", "en", ["monday", "wednesday", "friday"]),
    ],
)
def test_reads_the_days_monday_first(text: str, language: str, days: list[str]) -> None:
    assert WEEKDAYS.read(text, language) == days


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("разбуди в понедельник в 7", "ru"),  # once: a date
        ("будильник на завтра", "ru"),
        ("wake me on monday at 7", "en"),
        ("по будням", "de"),  # no word list
    ],
)
def test_no_repeat_is_none(text: str, language: str) -> None:
    assert WEEKDAYS.read(text, language) is None


def test_a_word_list_names_only_known_groups(tmp_path: Path) -> None:
    (tmp_path / "xx.toml").write_text('[weekdays]\nholidays = ["праздники"]\n', "utf-8")
    with pytest.raises(ValueError, match=r"xx\.toml: \[weekdays\] has no group 'holidays'"):
        Weekdays(tmp_path)
