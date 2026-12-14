from pathlib import Path

import pytest

from poltergeist_runtime import state
from poltergeist_runtime.state import HubKey, StateError, read_key, write_key

KEY = HubKey(url="ws://127.0.0.1:8765", token="secret")


def test_state_lives_where_xdg_says(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert state.directory() == tmp_path / "poltergeist"
    monkeypatch.delenv("XDG_STATE_HOME")
    assert state.directory() == Path.home() / ".local" / "state" / "poltergeist"


def test_a_key_is_read_back_as_written_by_its_user_only(tmp_path: Path) -> None:
    path = tmp_path / "poltergeist" / "local-hub.json"
    write_key(path, KEY)
    assert read_key(path) == KEY
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert [file.name for file in path.parent.iterdir()] == ["local-hub.json"]


def test_a_key_is_replaced_whole(tmp_path: Path) -> None:
    path = tmp_path / "local-hub.json"
    write_key(path, KEY)
    write_key(path, HubKey(url="ws://127.0.0.1:9000", token="new"))
    assert read_key(path) == HubKey(url="ws://127.0.0.1:9000", token="new")


def test_no_file_is_no_key(tmp_path: Path) -> None:
    assert read_key(tmp_path / "local-hub.json") is None


def test_a_broken_file_is_named(tmp_path: Path) -> None:
    path = tmp_path / "local-hub.json"
    path.write_text('{"url": "ws://127.0.0.1:8765"}', "utf-8")
    with pytest.raises(StateError, match=rf"^{path}: token: field required$"):
        read_key(path)
    path.write_text("{", "utf-8")
    with pytest.raises(StateError, match=rf"^{path}: invalid JSON"):
        read_key(path)
