"""No phrase may get a wrong language; unsure ones are reported. See docs/architecture/dialog.md."""

import asyncio
import tomllib
from importlib.metadata import entry_points
from pathlib import Path

from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.adapters.plugins import ENTRY_POINT_GROUP, choose_provider, load_plugins
from poltergeist_hub.application.config import load
from poltergeist_hub.bootstrap import PACKS
from poltergeist_sdk import LanguageDetector

HERE = Path(__file__).parent


def phrases(languages: frozenset[str]) -> list[tuple[str, str]]:
    """Every intents phrase is in its file's language."""
    found = tomllib.loads((HERE / "phrases.toml").read_text("utf-8"))
    for language in languages:
        intents = tomllib.loads((HERE.parent / "intents" / f"{language}.toml").read_text("utf-8"))
        found[language] += [phrase for listed in intents.values() for phrase in listed]
    return [(phrase, language) for language in sorted(languages) for phrase in found[language]]


def test_no_phrase_gets_a_wrong_language(eval_report: list[str]) -> None:
    languages = FluentPacks(PACKS).languages
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    config = load(plugins, {}, {}, languages=languages)  # defaults, not the user's file
    chosen = choose_provider(plugins, config, LanguageDetector)
    assert chosen, "no language detector installed"
    name, provider = chosen
    detector = provider.create(config.plugins[name])
    assert isinstance(detector, LanguageDetector)

    async def run() -> list[tuple[str, str, str | None]]:
        return [
            (phrase, expected, await detector.detect(phrase, languages))
            for phrase, expected in phrases(languages)
        ]

    results = asyncio.run(run())
    unsure = [phrase for phrase, _, got in results if got is None]
    wrong = [(phrase, got) for phrase, expected, got in results if got not in {None, expected}]
    eval_report.append(
        f"langid {name} among {', '.join(sorted(languages))}: {len(results)} phrases,"
        f" {len(wrong)} wrong, {len(unsure)} unsure {unsure}"
    )
    assert not wrong, f"phrase, detected: {wrong}"
