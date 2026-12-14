from dataclasses import dataclass
from pathlib import Path

import pytest

from poltergeist_runtime.config import ConfigError
from poltergeist_runtime.files import read_env, read_file
from poltergeist_runtime.plugins import load_plugins
from poltergeist_sdk import Plugin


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


def test_no_file_at_the_default_path_means_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert read_file(None, default="role.toml") == {}


def test_the_default_path_follows_xdg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "poltergeist").mkdir()
    (tmp_path / "poltergeist" / "role.toml").write_text("[room]\nname = 'hall'\n")
    assert read_file(None, default="role.toml") == {"room": {"name": "hall"}}


def test_a_broken_file_is_named_with_the_reason(tmp_path: Path) -> None:
    path = tmp_path / "role.toml"
    path.write_text("[room\n")
    with pytest.raises(ConfigError, match=rf"^{path}: Expected ']' at the end of a table"):
        read_file(path, default="role.toml")


def test_the_environment_wins_over_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("POLTERGEIST_TEST_A=from-file\nPOLTERGEIST_TEST_B=from-file\n")
    monkeypatch.setenv("POLTERGEIST_TEST_B", "from-env")
    env = read_env(tmp_path)
    assert (env["POLTERGEIST_TEST_A"], env["POLTERGEIST_TEST_B"]) == ("from-file", "from-env")
