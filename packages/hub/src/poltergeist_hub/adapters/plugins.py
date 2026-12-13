from collections.abc import Iterable, Sequence
from typing import Protocol

from poltergeist_hub.application.config import Config, port_key
from poltergeist_sdk import Embedder, Plugin
from poltergeist_sdk.providers import Provider

ENTRY_POINT_GROUP = "poltergeist.plugins"


class StartupError(Exception):
    """The hub can't start; the message says why and what to do."""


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


def choose_embedder(plugins: Sequence[Plugin], config: Config) -> tuple[str, Provider]:
    """The first in `[providers] embedder`, else the only one installed."""
    offers = {
        p.name: provider
        for p in plugins
        if p.name in config.plugins and (provider := p.providers.get(Embedder))
    }
    if order := config.providers.get(port_key(Embedder)):
        return order[0], offers[order[0]]
    if not offers:
        if disabled := [p.name for p in plugins if Embedder in p.providers]:
            raise StartupError(f"no embedder enabled: enable {', '.join(disabled)}")
        raise StartupError("no embedder installed: install poltergeist-embedding-fastembed")
    if len(offers) > 1:
        names = ", ".join(offers)
        raise StartupError(f"several embedders enabled ({names}): pick one in [providers] embedder")
    [(name, provider)] = offers.items()
    return name, provider


def start_embedder(plugins: Sequence[Plugin], config: Config) -> Embedder:
    """The chosen embedder, created with its plugin's settings."""
    name, provider = choose_embedder(plugins, config)
    try:
        embedder = provider.create(config.plugins[name])
    except Exception as error:
        raise StartupError(f"embedder {name} failed to start: {error}") from error
    if not isinstance(embedder, Embedder):
        raise StartupError(f"embedder {name} doesn't implement Embedder")
    return embedder
