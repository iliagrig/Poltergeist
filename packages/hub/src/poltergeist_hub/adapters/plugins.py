from collections.abc import Iterable, Sequence
from typing import Protocol

from poltergeist_sdk import Embedder, Plugin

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


def pick_embedder(plugins: Sequence[Plugin]) -> Embedder:
    """The one installed embedder. Config will choose among several: docs/adr/0009."""
    offers = [(p.name, provider) for p in plugins if (provider := p.providers.get(Embedder))]
    if not offers:
        raise StartupError("no embedder installed: install poltergeist-embedding-fastembed")
    if len(offers) > 1:
        names = ", ".join(name for name, _ in offers)
        raise StartupError(f"several embedders installed ({names}); keep one until config exists")
    [(name, provider)] = offers
    try:
        embedder = provider.create(None)
    except Exception as error:
        raise StartupError(f"embedder {name} failed to start: {error}") from error
    if not isinstance(embedder, Embedder):
        raise StartupError(f"embedder {name} doesn't implement Embedder")
    return embedder
