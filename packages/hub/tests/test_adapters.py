from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from poltergeist_hub.adapters.config_file import read_env, read_file
from poltergeist_hub.adapters.plugins import StartupError, load_plugins, start_embedder
from poltergeist_hub.application.config import ConfigError, load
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


def start(plugins: list[Plugin], data: dict[str, object] | None = None) -> Embedder:
    return start_embedder(plugins, load(plugins, data or {}, {}, languages={"en"}))


def test_the_one_embedder_is_picked() -> None:
    assert isinstance(start([Plugin("clock"), embedder_plugin("letters", letters)]), Letters)


def test_config_picks_among_several_embedders() -> None:
    plugins = [embedder_plugin("broken", broken), embedder_plugin("letters", letters)]
    assert isinstance(start(plugins, {"providers": {"embedder": ["letters"]}}), Letters)


@pytest.mark.parametrize(
    ("plugins", "data", "reason"),
    [
        ([Plugin("clock")], {}, "no embedder installed: install poltergeist-embedding-fastembed"),
        (
            [embedder_plugin("letters", letters)],
            {"plugins": {"letters": {"enabled": False}}},
            "no embedder enabled: enable letters",
        ),
        (
            [embedder_plugin("a", letters), embedder_plugin("b", letters)],
            {},
            r"several embedders enabled \(a, b\): pick one in \[providers\] embedder",
        ),
        ([embedder_plugin("letters", broken)], {}, "letters failed to start: no network"),
        ([embedder_plugin("letters", not_an_embedder)], {}, "doesn't implement Embedder"),
    ],
)
def test_without_a_working_embedder_the_hub_says_why(
    plugins: list[Plugin], data: dict[str, object], reason: str
) -> None:
    with pytest.raises(StartupError, match=reason):
        start(plugins, data)


def test_no_file_at_the_default_path_means_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert read_file(None) == {}


def test_the_default_path_follows_xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "poltergeist").mkdir()
    (tmp_path / "poltergeist" / "config.toml").write_text("[hub]\nlanguage = 'ru'\n")
    assert read_file(None) == {"hub": {"language": "ru"}}


def test_a_broken_file_is_named_with_the_reason(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[hub\n")
    with pytest.raises(ConfigError, match=rf"^{path}: Expected ']' at the end of a table"):
        read_file(path)


def test_the_environment_wins_over_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("POLTERGEIST_TEST_A=from-file\nPOLTERGEIST_TEST_B=from-file\n")
    monkeypatch.setenv("POLTERGEIST_TEST_B", "from-env")
    env = read_env(tmp_path)
    assert (env["POLTERGEIST_TEST_A"], env["POLTERGEIST_TEST_B"]) == ("from-file", "from-env")
