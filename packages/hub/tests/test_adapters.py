from collections.abc import Callable, Sequence
from dataclasses import dataclass

import pytest

from poltergeist_hub.adapters.plugins import StartupError, load_plugins, pick_embedder
from poltergeist_sdk import Embedder, Plugin


@dataclass(frozen=True)
class FakeEntryPoint:
    name: str
    target: object

    def load(self) -> object:
        return self.target


def test_plugins_load_sorted_by_name() -> None:
    entries = [FakeEntryPoint("timers", Plugin("timers")), FakeEntryPoint("clock", Plugin("clock"))]
    assert [plugin.name for plugin in load_plugins(entries)] == ["clock", "timers"]


def test_entry_point_must_name_a_plugin() -> None:
    with pytest.raises(TypeError, match="must name a Plugin"):
        load_plugins([FakeEntryPoint("clock", Plugin)])


def test_entry_point_name_is_the_plugin_name() -> None:
    with pytest.raises(ValueError, match="loads plugin 'timers'"):
        load_plugins([FakeEntryPoint("clock", Plugin("timers"))])


class Letters:
    threshold = 0.9
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


def embedder_plugin(name: str, factory: Callable[[], Embedder]) -> Plugin:
    plugin = Plugin(name)
    plugin.provider(factory)
    return plugin


def letters() -> Embedder:
    return Letters()


def broken() -> Embedder:
    raise OSError("no network")


def not_an_embedder() -> Embedder:
    return object()  # type: ignore[return-value]


def test_the_one_embedder_is_picked() -> None:
    assert isinstance(
        pick_embedder([Plugin("clock"), embedder_plugin("letters", letters)]), Letters
    )


@pytest.mark.parametrize(
    ("plugins", "reason"),
    [
        ([Plugin("clock")], "install poltergeist-embedding-fastembed"),
        (
            [embedder_plugin("a", letters), embedder_plugin("b", letters)],
            r"several embedders installed \(a, b\)",
        ),
        ([embedder_plugin("letters", broken)], "letters failed to start: no network"),
        ([embedder_plugin("letters", not_an_embedder)], "doesn't implement Embedder"),
    ],
)
def test_without_a_working_embedder_the_hub_says_why(plugins: list[Plugin], reason: str) -> None:
    with pytest.raises(StartupError, match=reason):
        pick_embedder(plugins)
