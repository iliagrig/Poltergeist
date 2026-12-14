"""Installed plugins, and the provider each port gets from them. See docs/adr/0008."""

from collections.abc import Iterable, Sequence
from typing import Protocol

from poltergeist_runtime.config import Config, port_key
from poltergeist_sdk import Plugin
from poltergeist_sdk.providers import Provider

ENTRY_POINT_GROUP = "poltergeist.plugins"

type Chosen = tuple[str, Provider]
"""A plugin's name and its provider."""


class StartupError(Exception):
    """A role can't start; the message says why and what to do."""


class EntryPoint(Protocol):
    @property
    def name(self) -> str: ...

    def load(self) -> object: ...


def load_plugins(entries: Iterable[EntryPoint]) -> list[Plugin]:
    """Loads one plugin per entry point; the entry point's name must be the plugin's name."""
    plugins = []
    for entry in entries:
        plugin = entry.load()
        if not isinstance(plugin, Plugin):
            raise TypeError(f"entry point {entry.name!r} must name a Plugin, not {plugin!r}")
        if plugin.name != entry.name:
            raise ValueError(f"entry point {entry.name!r} loads plugin {plugin.name!r}")
        plugins.append(plugin)
    return sorted(plugins, key=lambda plugin: plugin.name)


def choose_provider(plugins: Sequence[Plugin], config: Config, port: type) -> Chosen | None:
    """The first in `[providers]` that's on, else the only one on; None if none is."""
    offers = {
        p.name: provider
        for p in plugins
        if p.name in config.plugins and (provider := p.providers.get(port))
    }
    key = port_key(port)
    if order := config.providers.get(key):
        return next(((name, offers[name]) for name in order if name in offers), None)
    if len(offers) > 1:
        names = ", ".join(offers)
        raise StartupError(
            f"several {noun(port)}s enabled ({names}): pick one in [providers] {key}"
        )
    return next(iter(offers.items()), None)


def require_provider(plugins: Sequence[Plugin], config: Config, port: type, install: str) -> Chosen:
    """For what can't run without the port: none says why, and what to do."""
    if chosen := choose_provider(plugins, config, port):
        return chosen
    name = noun(port)
    offering = [p.name for p in plugins if port in p.providers]
    for plugin in offering:
        if reason := config.off.get(plugin):
            raise StartupError(f"{name} {plugin} is off: {reason}")
    if offering:
        raise StartupError(f"no {name} enabled: enable {', '.join(offering)}")
    raise StartupError(f"no {name} installed: install {install}")


def create(chosen: Chosen, config: Config) -> object:
    """The provider, created with its plugin's settings."""
    name, provider = chosen
    try:
        return provider.create(config.plugins[name])
    except Exception as error:
        raise StartupError(f"{noun(provider.port)} {name} failed to start: {error}") from error


def noun(port: type) -> str:
    """The port as a user reads it: VoiceActivityDetector → voice activity detector."""
    return port_key(port).replace("_", " ")
