from collections.abc import Iterable
from typing import Protocol

from poltergeist_sdk import Plugin

ENTRY_POINT_GROUP = "poltergeist.plugins"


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
