"""No phrase may run the wrong command; hits are reported. See docs/architecture/intents.md."""

import asyncio
import tomllib
from importlib.metadata import entry_points
from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.durations import Durations
from felix_hub.adapters.plugins import start_embedder
from felix_hub.application.arguments import Arguments
from felix_hub.application.config import load
from felix_hub.application.intents import SemanticMatcher
from felix_runtime.plugins import ENTRY_POINT_GROUP, load_plugins
from felix_sdk import Embedder

NONE = "none"
HERE = Path(__file__).parent
LANGUAGES = sorted(path.stem for path in HERE.glob("*.toml"))


@pytest.fixture(scope="module")
def system() -> tuple[SemanticMatcher, Embedder, set[str]]:
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    specs = [command.spec for plugin in plugins for command in plugin.commands.values()]
    defaults = load(plugins, {}, {}, languages={"en"})  # not the user's file
    embedder = start_embedder(plugins, defaults)
    arguments = Arguments({"duration": Durations(files("felix_hub") / "language")})
    matcher = asyncio.run(SemanticMatcher.create(embedder, specs, arguments))
    return matcher, embedder, {spec.name for spec in specs}


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_phrase_runs_the_wrong_command(
    language: str,
    system: tuple[SemanticMatcher, Embedder, set[str]],
    eval_report: list[str],
) -> None:
    matcher, embedder, installed = system
    cases: dict[str, list[str]] = tomllib.loads((HERE / f"{language}.toml").read_text("utf-8"))
    assert cases.keys() <= installed | {NONE}, "evals name commands nobody installed"

    async def run() -> list[tuple[str, str, str, float]]:
        results = []
        for expected, phrases in cases.items():
            for phrase in phrases:
                intent = await matcher.match(phrase, language)
                [(_, score), *_] = await matcher.ranked(phrase)
                results.append((phrase, expected, intent.command if intent else NONE, score))
        return results

    results = asyncio.run(run())
    hits = [r for r in results if r[1] != NONE and r[2] == r[1]]
    misses = [r for r in results if r[1] != NONE and r[2] == NONE]
    wrong = [r for r in results if r[2] not in {NONE, r[1]}]
    closest_none = max((r for r in results if r[1] == NONE), key=lambda r: r[3])
    eval_report.append(
        f"intents {language}: {len(hits)} of {len(hits) + len(misses)} hit, {len(wrong)} wrong;"
        f" threshold {embedder.threshold}, closest none {closest_none[3]:.2f} {closest_none[0]!r},"
        f" misses {[(r[0], round(r[3], 2)) for r in misses]}"
    )
    assert not wrong, f"phrase, expected, got, score: {wrong}"
