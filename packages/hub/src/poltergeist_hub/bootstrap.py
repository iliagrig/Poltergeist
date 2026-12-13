"""Composition root: plugins → object graph → the `polter` command."""

import argparse
import asyncio
from collections.abc import Sequence
from importlib.metadata import entry_points

from poltergeist_hub.adapters.cli import chat
from poltergeist_hub.adapters.exact_matcher import ExactMatcher
from poltergeist_hub.adapters.plugins import ENTRY_POINT_GROUP, load_plugins
from poltergeist_hub.adapters.replies import load_templates
from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.replies import Replies
from poltergeist_protocol import Actor


def build_assistant(language: str = "en") -> Assistant:
    plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
    commands = CommandRegistry(c for plugin in plugins for c in plugin.commands.values())
    # The home zone becomes config with docs/adr/0009; until then, the system's.
    replies = Replies(load_templates(plugins, language), zone=None)
    return Assistant(ExactMatcher(commands.specs), commands, replies)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="polter", description="Talk to Polter.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("chat", help="type phrases, read answers; Ctrl-D to quit")
    parser.parse_args(argv)
    try:
        asyncio.run(chat(build_assistant(), Actor(node="cli")))
    except KeyboardInterrupt:
        return 130
    return 0
