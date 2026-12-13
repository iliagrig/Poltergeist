"""A phrase's language with lingua. See docs/architecture/dialog.md#language-detector."""

import unicodedata
from collections.abc import Collection

from lingua import Language, LanguageDetectorBuilder
from lingua import LanguageDetector as Lingua

from poltergeist_sdk import LanguageDetector, Plugin

# Set by evals/langid: below it lingua is unsure, and the hub falls back to its
# usual language, which is likelier right than a guess.
MINIMUM_RELATIVE_DISTANCE = 0.2

# Packs are named by ISO 639-1 codes, or 639-3 where a language has none.
LANGUAGES = {
    code.name.lower(): language
    for language in Language.all()
    for code in (language.iso_code_639_1, language.iso_code_639_3)
}

plugin = Plugin("lingua")


class LinguaDetector:
    def __init__(self) -> None:
        self._detectors: dict[frozenset[Language], Lingua] = {}

    async def detect(self, text: str, among: Collection[str]) -> str | None:
        codes = {language: code for code in among if (language := LANGUAGES.get(code))}
        if len(codes) <= 1:
            return next(iter(codes.values()), None)
        language = self._detector(frozenset(codes)).detect_language_of(_without_names(text))
        return codes.get(language) if language else None

    def _detector(self, languages: frozenset[Language]) -> Lingua:
        if languages not in self._detectors:
            self._detectors[languages] = (
                LanguageDetectorBuilder.from_languages(*languages)
                .with_minimum_relative_distance(MINIMUM_RELATIVE_DISTANCE)
                .build()
            )
        return self._detectors[languages]


def _without_names(text: str) -> str:
    """Latin words in a phrase with another script are names: "включи Imagine Dragons"."""
    words = [word for word in text.split() if not _latin(word)]
    return " ".join(words) or text


def _latin(word: str) -> bool:
    return all(unicodedata.name(char, "").startswith("LATIN") for char in word if char.isalpha())


@plugin.provider
def detector() -> LanguageDetector:
    return LinguaDetector()
