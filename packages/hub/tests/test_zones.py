from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.zones import Zones

ZONES = Zones(files("felix_hub") / "language")


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("который час в Токио", "Asia/Tokyo"),
        ("сколько времени в Нью-Йорке", "America/New_York"),
        ("сколько сейчас в Новосибирске", "Asia/Novosibirsk"),
        ("который час в Сиднее", "Australia/Sydney"),
        ("время в Париже", "Europe/Paris"),
        ("какое время сейчас в Японии", "Asia/Tokyo"),
        ("который час в Великобритании", "Europe/London"),
        ("который час в Китае", "Asia/Shanghai"),
        ("который час в Германии", "Europe/Berlin"),
    ],
)
def test_reads_russian_cities_and_countries_in_any_case(text: str, zone: str) -> None:
    assert ZONES.read(text, "ru") == zone


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("what time is it in Tokyo", "Asia/Tokyo"),
        ("time in New York", "America/New_York"),
        ("what time is it in India", "Asia/Kolkata"),
    ],
)
def test_reads_english(text: str, zone: str) -> None:
    assert ZONES.read(text, "en") == zone


@pytest.mark.parametrize(
    "text",
    [
        "который час в Урюпинске",
        "который час в России",  # several zones and no primary one: name a city
        "который час на Дальнем Востоке",  # not Antarctica's «Восток»
        "который час в Пекине",  # no zone is named for it
        "который час",
    ],
)
def test_a_phrase_without_a_known_place_has_no_zone(text: str) -> None:
    assert ZONES.read(text, "ru") is None


def test_a_language_without_a_word_list_has_cldrs_names(tmp_path: Path) -> None:
    assert Zones(tmp_path).read("Wie spät ist es in Wien?", "de") == "Europe/Vienna"


@pytest.mark.parametrize(
    ("text", "language", "said"),
    [
        ("который час в Нью-Йорке?", "ru", "Нью-Йорке"),
        ("time in New York, please", "en", "New York"),
        ("который час", "ru", None),
    ],
)
def test_tells_where_the_place_is_said(text: str, language: str, said: str | None) -> None:
    assert [text[start:end] for start, end in ZONES.where(text, language)] == (
        [said] if said else []
    )
