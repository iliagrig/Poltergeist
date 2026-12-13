import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from poltergeist_hub import bootstrap
from poltergeist_sdk import Embedder, Plugin, secret


class Letters:
    threshold = 0.9
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


def letters() -> Plugin:
    plugin = Plugin("letters")

    @plugin.provider
    def embedder() -> Embedder:
        return Letters()

    return plugin


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No config file or .env of the user's leaks in."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def installed(monkeypatch: pytest.MonkeyPatch, *plugins: Plugin) -> None:
    monkeypatch.setattr(bootstrap, "load_plugins", lambda _: list(plugins))


@pytest.mark.usefixtures("home")
def test_polter_says_why_it_cant_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, Plugin("clock"))
    assert bootstrap.main(["chat"]) == 1
    assert capsys.readouterr().err == (
        "polter: no embedder installed: install poltergeist-embedding-fastembed\n"
    )


def test_polter_names_the_embedder_turned_off(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    (home / "config.toml").write_text("[plugins.letters]\nenabled = false\n", encoding="utf-8")
    assert bootstrap.main(["--config", str(home / "config.toml"), "chat"]) == 1
    assert capsys.readouterr().err == "polter: no embedder enabled: enable letters\n"


def test_config_check_names_the_file_and_each_problem(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    path = home / "poltergeist" / "config.toml"
    path.parent.mkdir()
    path.write_text('version = 2\n[hub]\nlanguage = "xx"\n', encoding="utf-8")
    assert bootstrap.main(["config", "check"]) == 1
    assert capsys.readouterr().err == (
        f"polter: {path}: version: this hub reads version 1, not 2\n"
        f"{path}: hub.language: no language pack for 'xx'; there are en, ru\n"
    )


@pytest.mark.usefixtures("home")
def test_config_check_passes_without_a_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    assert bootstrap.main(["config", "check"]) == 0
    assert capsys.readouterr().out == "config: ok\n"


class WeatherConfig(BaseModel):
    api_key: SecretStr = secret("WEATHER_API_KEY")


@pytest.mark.usefixtures("home")
def test_polter_runs_without_a_plugin_whose_key_is_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("WEATHER_API_KEY", raising=False)
    installed(monkeypatch, letters(), Plugin("weather", config=WeatherConfig))
    assert bootstrap.main(["config", "check"]) == 0
    assert capsys.readouterr() == (
        "config: ok\n",
        "polter: warning: weather is off: set WEATHER_API_KEY in the environment or .env\n",
    )


@pytest.mark.usefixtures("home")
def test_voice_needs_speech_providers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    assert bootstrap.main(["voice"]) == 1
    assert capsys.readouterr().err == (
        "polter: no speech to text installed: install poltergeist-stt-gladia\n"
    )


def test_a_named_file_must_exist(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert bootstrap.main(["--config", str(home / "nope.toml"), "config", "check"]) == 1
    assert capsys.readouterr().err == f"polter: {home / 'nope.toml'}: no such file\n"


@pytest.mark.usefixtures("home")
def test_config_schema_prints_json_schema(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    assert bootstrap.main(["config", "schema"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert schema["properties"]["plugins"]["properties"].keys() == {"letters"}
