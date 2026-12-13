import asyncio

import pytest

from poltergeist_langid_lingua import LinguaDetector, detector
from poltergeist_sdk import LanguageDetector


def detect(text: str, among: tuple[str, ...] = ("en", "ru")) -> str | None:
    return asyncio.run(LinguaDetector().detect(text, among))


def test_the_provider_fits_the_port() -> None:
    assert isinstance(detector(), LanguageDetector)


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("ok", "en"),
        ("да", "ru"),
        ("включи Imagine Dragons", "ru"),
        ("открой YouTube", "ru"),
        ("play Кино", "ru"),
    ],
)
def test_latin_words_in_another_script_are_names(text: str, language: str) -> None:
    assert detect(text) == language


def test_the_answer_is_one_of_the_given_languages() -> None:
    assert detect("wie spät ist es", among=("de", "en", "ru")) == "de"
    assert detect("wie spät ist es", among=("en", "ru")) == "en"


def test_codes_may_be_iso_639_3() -> None:
    assert detect("который час", among=("eng", "rus")) == "rus"


def test_unsure_is_none() -> None:
    assert detect("ok", among=("de", "en", "fr")) is None


@pytest.mark.parametrize(
    ("among", "language"), [(("ru",), "ru"), (("en", "tlh"), "en"), (("tlh",), None), ((), None)]
)
def test_one_known_language_needs_no_detection(
    among: tuple[str, ...], language: str | None
) -> None:
    assert detect("hello", among=among) == language
