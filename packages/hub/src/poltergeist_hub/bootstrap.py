"""Composition root: plugins → object graph → the `polter` command."""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from importlib.metadata import entry_points
from importlib.resources import files

from poltergeist_hub.adapters.cli import chat
from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.adapters.plugins import (
    ENTRY_POINT_GROUP,
    StartupError,
    load_plugins,
    pick_embedder,
)
from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.intents import SemanticMatcher
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor

DEFAULT_LANGUAGE = "en"


async def build_assistant() -> Assistant:
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    commands = CommandRegistry(c for plugin in plugins for c in plugin.commands.values())
    packs = FluentPacks(files("poltergeist_hub") / "language")
    # The default language and home zone become config with docs/adr/0009.
    replies = Replies(packs, default=DEFAULT_LANGUAGE, zone=None)
    matcher = await SemanticMatcher.create(pick_embedder(plugins), commands.specs)
    return Assistant(matcher, commands, replies)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="polter", description="Talk to Polter.")
    commands = parser.add_subparsers(dest="command", required=True)
    talk = commands.add_parser("chat", help="type phrases, read answers; Ctrl-D to quit")
    # Until text gets a language detector, the user says which language they type in.
    talk.add_argument("--language", default=DEFAULT_LANGUAGE, help="e.g. ru; default: %(default)s")
    args = parser.parse_args(argv)
    try:
        asyncio.run(_chat(args.language))
    except StartupError as error:
        sys.stderr.write(f"polter: {error}\n")
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


async def _chat(language: str) -> None:
    await chat(await build_assistant(), language=language, actor=Actor(node="cli"))
