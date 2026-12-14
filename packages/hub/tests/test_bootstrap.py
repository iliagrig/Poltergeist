import asyncio
import errno
import json
import sys
from collections.abc import AsyncIterable, AsyncIterator, Callable, Collection, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import BaseModel, SecretStr

import poltergeist_hub.adapters
from poltergeist_hub import bootstrap
from poltergeist_hub.application.listening import Listener
from poltergeist_hub.application.voice import Voice
from poltergeist_sdk import (
    Embedder,
    Plugin,
    SpeechToText,
    TextToSpeech,
    Transcript,
    VoiceActivityDetector,
    secret,
)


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
    (home / "hub.toml").write_text("[plugins.letters]\nenabled = false\n", encoding="utf-8")
    assert bootstrap.main(["--config", str(home / "hub.toml"), "chat"]) == 1
    assert capsys.readouterr().err == "polter: no embedder enabled: enable letters\n"


def test_config_check_names_the_file_and_each_problem(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    installed(monkeypatch, letters())
    path = home / "poltergeist" / "hub.toml"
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


class Speech:
    """Speech to text, text to speech and voice activity: hears nonzero audio as speech."""

    sample_rate = 16_000

    def __init__(self) -> None:
        self.chunks = 0

    async def transcribe(self, audio: AsyncIterable[bytes], _: Collection[str]) -> Transcript:
        self.chunks = len([chunk async for chunk in audio])
        return Transcript("", None)

    async def synthesize(self, text: str, _: str) -> AsyncIterator[bytes]:
        yield text.encode()

    def listen(self) -> Callable[[bytes], bool]:
        return any


def speech(engine: Speech, *, vad: bool) -> Plugin:
    plugin = Plugin("speech")

    @plugin.provider
    def stt() -> SpeechToText:
        return engine

    @plugin.provider
    def tts() -> TextToSpeech:
        return engine

    if vad:

        @plugin.provider
        def ears() -> VoiceActivityDetector:
            return engine

    return plugin


def started_voice(monkeypatch: pytest.MonkeyPatch, *plugins: Plugin) -> tuple[Voice, Listener]:
    """Runs `polter voice` with no mic, speaker or keyboard; returns its voice turn and listener."""
    audio = ModuleType("audio")
    audio.Speaker = audio.Recording = object  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "poltergeist_hub.adapters.audio", audio)
    monkeypatch.setattr(poltergeist_hub.adapters, "audio", audio, raising=False)
    started: list[tuple[Voice, Listener]] = []

    async def console(turns: Voice, listener: Listener, *_: object, **__: object) -> None:
        started.append((turns, listener))

    monkeypatch.setattr(bootstrap, "voice", console)
    installed(monkeypatch, letters(), *plugins)
    assert bootstrap.main(["voice"]) == 0
    [voice] = started
    return voice


async def chunks(*recorded: bytes) -> AsyncIterator[bytes]:
    for chunk in recorded:
        yield chunk


def test_voice_ends_a_phrase_on_the_pause_set_in_the_file(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / "poltergeist").mkdir()
    (home / "poltergeist" / "hub.toml").write_text("[voice]\npause = 0.8\n", encoding="utf-8")
    engine = Speech()
    turns, listener = started_voice(monkeypatch, speech(engine, vad=True))
    assert capsys.readouterr().err == ""
    loud, hush = b"\x01\x00" * 1600, bytes(3200)
    asyncio.run(turns.hear(listener.phrase(chunks(loud, *[hush] * 20))))
    assert engine.chunks == 1 + 8


@pytest.mark.usefixtures("home")
def test_voice_without_a_voice_activity_detector_ends_a_phrase_on_enter(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _, listener = started_voice(monkeypatch, speech(Speech(), vad=False))
    assert not listener.ends_on_pause
    assert capsys.readouterr().err == (
        "polter: warning: no voice activity detector installed: "
        "install poltergeist-vad-silero; Enter ends a phrase\n"
    )


class NodeServer:
    """Stands in for the hub's server: notes where it listens, then the user presses Ctrl-C."""

    def __init__(self, refused: OSError | None = None) -> None:
        self.refused = refused
        self.where: tuple[str, int] | None = None

    def __call__(self, _: Voice) -> NodeServer:
        return self

    @asynccontextmanager
    async def serving(self, host: str, port: int) -> AsyncIterator[str]:
        if self.refused:
            raise self.refused
        self.where = (host, port)
        asyncio.get_running_loop().call_soon(ctrl_c)
        yield f"ws://{host}:{port}"


def ctrl_c() -> None:
    raise KeyboardInterrupt


def test_the_hub_listens_where_the_file_says(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / "poltergeist").mkdir()
    (home / "poltergeist" / "hub.toml").write_text('[hub]\nlisten = "[::1]:9000"\n', "utf-8")
    server = NodeServer()
    monkeypatch.setattr(bootstrap, "NodeServer", server)
    installed(monkeypatch, letters(), speech(Speech(), vad=False))
    assert bootstrap.main(["hub"]) == 130
    assert server.where == ("::1", 9000)
    assert capsys.readouterr() == ("polter: nodes connect to ws://::1:9000\n", "")


@pytest.mark.usefixtures("home")
def test_the_hub_says_why_it_cant_listen(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    taken = OSError(errno.EADDRINUSE, "Address already in use")
    monkeypatch.setattr(bootstrap, "NodeServer", NodeServer(refused=taken))
    installed(monkeypatch, letters(), speech(Speech(), vad=False))
    assert bootstrap.main(["hub"]) == 1
    assert capsys.readouterr().err == (
        "polter: can't listen on 127.0.0.1:8765: Address already in use\n"
    )
