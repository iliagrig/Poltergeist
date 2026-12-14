"""Composition root: plugins → object graph → the `polter` command."""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from importlib.metadata import entry_points
from importlib.resources import files
from pathlib import Path

from poltergeist_hub.adapters.cli import chat, voice
from poltergeist_hub.adapters.fluent_packs import FluentPacks
from poltergeist_hub.adapters.node_server import NodeServer
from poltergeist_hub.adapters.plugins import (
    choose_embedder,
    start_embedder,
    start_language_detector,
    start_speech_to_text,
    start_text_to_speech,
    start_voice_activity_detector,
)
from poltergeist_hub.application.assistant import Assistant
from poltergeist_hub.application.commands import CommandRegistry
from poltergeist_hub.application.config import Config, address, json_schema, load
from poltergeist_hub.application.intents import SemanticMatcher
from poltergeist_hub.application.listening import Listener
from poltergeist_hub.application.replies import Replies
from poltergeist_hub.application.voice import Voice
from poltergeist_protocol import Actor
from poltergeist_runtime.config import ConfigError
from poltergeist_runtime.files import default_path, read_env, read_file, shown
from poltergeist_runtime.plugins import (
    ENTRY_POINT_GROUP,
    StartupError,
    choose_provider,
    load_plugins,
)
from poltergeist_sdk import (
    LanguageDetector,
    Plugin,
    SpeechToText,
    TextToSpeech,
    VoiceActivityDetector,
)

PACKS = files("poltergeist_hub") / "language"
FILE = "hub.toml"
"""The hub's config file, without `--config`."""


async def build_assistant(plugins: Sequence[Plugin], config: Config) -> Assistant:
    active = [plugin for plugin in plugins if plugin.name in config.plugins]
    commands = CommandRegistry(
        command.configured(config.plugins[plugin.name])
        for plugin in active
        for command in plugin.commands.values()
    )
    replies = Replies(FluentPacks(PACKS), default=config.hub.language, zone=config.hub.zone)
    matcher = await SemanticMatcher.create(start_embedder(plugins, config), commands.specs)
    return Assistant(matcher, commands, replies, start_language_detector(plugins, config))


def read_config(plugins: Sequence[Plugin], path: Path | None) -> Config:
    """The checked config; every problem in one ConfigError."""
    data = read_file(path, default=FILE)
    source = shown(path or default_path(FILE))
    languages = FluentPacks(PACKS).languages
    try:
        return load(plugins, data, read_env(Path.cwd()), languages=languages)
    except ConfigError as error:
        raise ConfigError(error.problems, source) from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="polter", description="Talk to Polter.")
    parser.add_argument(
        "--config", type=Path, help=f"default: {shown(default_path(FILE))}, if it exists"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("hub", help="answer the nodes that connect; Ctrl-C to quit")
    commands.add_parser("chat", help="type phrases, read answers; Ctrl-D to quit")
    commands.add_parser("voice", help="Enter, then speak: Polter answers aloud; Ctrl-D to quit")
    config = commands.add_parser("config", help="check the config or print its JSON Schema")
    actions = config.add_subparsers(dest="action", required=True)
    actions.add_parser("check", help="find every problem in the config and exit")
    actions.add_parser("schema", help="print the JSON Schema of the config file, for editors")
    args = parser.parse_args(argv)
    try:
        plugins = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
        if args.command == "config" and args.action == "schema":
            sys.stdout.write(json.dumps(json_schema(plugins), indent=2, ensure_ascii=False) + "\n")
            return 0
        settings = read_config(plugins, args.config)
        if args.command == "config":
            choose_embedder(plugins, settings)
            for port in (LanguageDetector, SpeechToText, TextToSpeech, VoiceActivityDetector):
                choose_provider(plugins, settings, port)
            _warn(settings)
            sys.stdout.write("config: ok\n")
            return 0
        run = {"hub": _hub, "chat": _chat, "voice": _voice}[args.command]
        asyncio.run(run(plugins, settings))
    except (ConfigError, StartupError) as error:
        sys.stderr.write(f"polter: {error}\n")
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


async def _hub(plugins: Sequence[Plugin], config: Config) -> None:
    stt = start_speech_to_text(plugins, config)
    tts = start_text_to_speech(plugins, config)
    assistant = await build_assistant(plugins, config)
    _warn(config)
    server = NodeServer(Voice(assistant, stt, tts))
    try:
        async with server.serving(*address(config.hub.listen)) as url:
            sys.stdout.write(f"polter: nodes connect to {url}\n")
            sys.stdout.flush()
            await asyncio.Event().wait()
    except OSError as error:
        raise StartupError(f"can't listen on {config.hub.listen}: {error.strerror}") from error


async def _chat(plugins: Sequence[Plugin], config: Config) -> None:
    assistant = await build_assistant(plugins, config)
    _warn(config)
    await chat(assistant, actor=Actor(node="cli"))


async def _voice(plugins: Sequence[Plugin], config: Config) -> None:
    stt = start_speech_to_text(plugins, config)
    tts = start_text_to_speech(plugins, config)
    try:
        vad, without = start_voice_activity_detector(plugins, config), []
    except StartupError as error:
        vad, without = None, [f"{error}; Enter ends a phrase"]
    from poltergeist_hub.adapters import audio  # noqa: PLC0415 - PortAudio loads only for voice

    assistant = await build_assistant(plugins, config)
    _warn(config, *without)
    listener = Listener(vad, pause=config.voice.pause)
    turns = Voice(assistant, stt, tts)
    await voice(turns, listener, audio.Speaker(), audio.Recording, actor=Actor(node="cli"))


def _warn(config: Config, *more: str) -> None:
    """Once Polter runs: what it runs without."""
    reasons = [f"{name} is off: {reason}" for name, reason in config.off.items()]
    for reason in [*reasons, *more]:
        sys.stderr.write(f"polter: warning: {reason}\n")
