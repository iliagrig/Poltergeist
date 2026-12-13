"""Composition root: plugins → object graph → the `polter` command."""

import argparse
import asyncio
from collections.abc import Sequence
from importlib.metadata import entry_points
from importlib.resources import files

from poltergeist_hub.adapters.cli import chat
from poltergeist_hub.adapters.exact_matcher import ExactMatcher
from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.adapters.plugins import ENTRY_POINT_GROUP, load_plugins
from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor

DEFAULT_LANGUAGE = "en"


def build_assistant() -> Assistant:
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    commands = CommandRegistry(c for plugin in plugins for c in plugin.commands.values())
    packs = FluentPacks(files("poltergeist_hub") / "language")
    # The default language and home zone become config with docs/adr/0009.
    replies = Replies(packs, default=DEFAULT_LANGUAGE, zone=None)
    return Assistant(ExactMatcher(commands.specs), commands, replies)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="polter", description="Talk to Polter.")
    commands = parser.add_subparsers(dest="command", required=True)
    talk = commands.add_parser("chat", help="type phrases, read answers; Ctrl-D to quit")
    # Until text gets a language detector, the user says which language they type in.
    talk.add_argument("--language", default=DEFAULT_LANGUAGE, help="e.g. ru; default: %(default)s")
    args = parser.parse_args(argv)
    try:
        asyncio.run(chat(build_assistant(), language=args.language, actor=Actor(node="cli")))
    except KeyboardInterrupt:
        return 130
    return 0
