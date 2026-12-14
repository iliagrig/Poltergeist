"""Composition root: plugins → object graph → the `polter-node` command."""

import argparse
import asyncio
import sys
from collections.abc import Collection, Sequence
from importlib.metadata import entry_points
from pathlib import Path

from poltergeist_node.adapters.console import talk
from poltergeist_node.adapters.hub_link import HubLink, HubRefusedError
from poltergeist_node.adapters.plugins import PORTS, start_voice_activity_detector
from poltergeist_node.application.config import Config, load
from poltergeist_node.application.listening import Listener
from poltergeist_protocol import Capability, Hello
from poltergeist_runtime.config import ConfigError
from poltergeist_runtime.files import default_path, read_env, read_file, shown
from poltergeist_runtime.logs import to_stderr
from poltergeist_runtime.plugins import ENTRY_POINT_GROUP, StartupError, load_plugins
from poltergeist_runtime.state import LOCAL_HUB, StateError, directory, read_key
from poltergeist_sdk import Plugin

FILE = "node.toml"
"""The node's config file, without `--config`."""


def read_config(
    plugins: Sequence[Plugin], path: Path | None, *, elsewhere: Collection[str] = ()
) -> Config:
    """The checked config; every problem in one ConfigError."""
    data = read_file(path, default=FILE)
    try:
        return load(plugins, data, read_env(Path.cwd()), elsewhere=elsewhere)
    except ConfigError as error:
        raise ConfigError(error.problems, shown(path or default_path(FILE))) from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="polter-node", description="Polter's ears and mouth: talk to the hub."
    )
    parser.add_argument(
        "--config", type=Path, help=f"default: {shown(default_path(FILE))}, if it exists"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="log debug too, tracebacks included"
    )
    args = parser.parse_args(argv)
    with to_stderr(verbose=args.verbose):
        return _main(args)


def _main(args: argparse.Namespace) -> int:
    try:
        installed = load_plugins(entry_points(group=ENTRY_POINT_GROUP))
        plugins = [plugin for plugin in installed if plugin.providers.keys() & PORTS]
        elsewhere = {plugin.name for plugin in installed} - {plugin.name for plugin in plugins}
        asyncio.run(_run(plugins, read_config(plugins, args.config, elsewhere=elsewhere)))
    except (ConfigError, StartupError, StateError, HubRefusedError) as error:
        sys.stderr.write(f"polter-node: {error}\n")
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


async def _run(plugins: Sequence[Plugin], config: Config) -> None:
    try:
        vad, without = start_voice_activity_detector(plugins, config), []
    except StartupError as error:
        vad, without = None, [f"{error}; Enter ends a phrase"]
    from poltergeist_node.adapters import audio  # noqa: PLC0415 - PortAudio loads only to run

    _warn(config, *without)
    hello = Hello(node=config.node.name, capabilities=frozenset(Capability))
    link = HubLink(lambda: read_key(directory() / LOCAL_HUB), hello)
    listener = Listener(vad, pause=config.voice.pause)
    linking = asyncio.create_task(link.run())
    tried = asyncio.create_task(link.tried.wait())
    try:
        # "connected" comes before the prompt, and a node the hub refuses doesn't prompt.
        await asyncio.wait([linking, tried], return_when=asyncio.FIRST_COMPLETED)
        if not linking.done():
            talking = asyncio.create_task(talk(link, listener, audio.Speaker(), audio.Recording))
            done, _ = await asyncio.wait([linking, talking], return_when=asyncio.FIRST_COMPLETED)
            talking.cancel()
            if talking in done:
                talking.result()
    finally:
        tried.cancel()
        linking.cancel()
    if linking.done():
        linking.result()  # raises why the hub refused the node


def _warn(config: Config, *more: str) -> None:
    """Once the node runs: what it runs without."""
    reasons = [f"{name} is off: {reason}" for name, reason in config.off.items()]
    for reason in [*reasons, *more]:
        sys.stderr.write(f"polter-node: warning: {reason}\n")
