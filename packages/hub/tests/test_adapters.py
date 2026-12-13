from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import BaseModel, SecretStr

from poltergeist_hub.adapters.config_file import read_env, read_file
from poltergeist_hub.adapters.plugins import (
    StartupError,
    load_plugins,
    start_embedder,
    start_language_detector,
    start_speech_to_text,
    start_text_to_speech,
    start_voice_activity_detector,
)
from poltergeist_hub.application.config import ConfigError, load
from poltergeist_sdk import (
    Embedder,
    LanguageDetector,
    Plugin,
    SpeechToText,
    TextToSpeech,
    VoiceActivityDetector,
    secret,
)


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


class KeyConfig(BaseModel):
    api_key: SecretStr = secret("LETTERS_API_KEY")


def keyed(name: str) -> Plugin:
    plugin = Plugin(name, config=KeyConfig)

    @plugin.provider
    def embedder() -> Embedder:
        return Letters()

    return plugin


def test_the_one_embedder_is_picked() -> None:
    assert isinstance(start([Plugin("clock"), embedder_plugin("letters", letters)]), Letters)


def test_config_picks_among_several_embedders() -> None:
    plugins = [embedder_plugin("broken", broken), embedder_plugin("letters", letters)]
    assert isinstance(start(plugins, {"providers": {"embedder": ["letters"]}}), Letters)


def test_an_embedder_without_its_key_is_skipped_for_the_next() -> None:
    plugins = [keyed("keyed"), embedder_plugin("letters", letters)]
    data: dict[str, object] = {"providers": {"embedder": ["keyed", "letters"]}}
    assert isinstance(start(plugins, data), Letters)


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
        (
            [keyed("keyed")],
            {},
            r"embedder keyed is off: set LETTERS_API_KEY in the environment or \.env",
        ),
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


class English:
    async def detect(self, text: str, among: Collection[str]) -> str | None:
        return "en" if text.isascii() and "en" in among else None


def detector_plugin(name: str, factory: Callable[[], LanguageDetector]) -> Plugin:
    plugin = Plugin(name)
    plugin.provider(factory)
    return plugin


def english() -> LanguageDetector:
    return English()


def not_a_detector() -> LanguageDetector:
    return object()  # type: ignore[return-value]


def detector(plugins: list[Plugin], data: dict[str, object] | None = None) -> object:
    return start_language_detector(plugins, load(plugins, data or {}, {}, languages={"en"}))


def test_the_one_detector_is_started() -> None:
    assert isinstance(detector([Plugin("clock"), detector_plugin("english", english)]), English)


@pytest.mark.parametrize(
    "data", [None, {"plugins": {"english": {"enabled": False}}}], ids=["none", "disabled"]
)
def test_without_a_detector_the_hub_runs_on(data: dict[str, object] | None) -> None:
    plugins = [Plugin("clock")] if data is None else [detector_plugin("english", english)]
    assert detector(plugins, data) is None


@pytest.mark.parametrize(
    ("plugins", "reason"),
    [
        (
            [detector_plugin("a", english), detector_plugin("b", english)],
            r"several language detectors enabled \(a, b\): pick one in \[providers\] "
            "language_detector",
        ),
        ([detector_plugin("x", not_a_detector)], "x doesn't implement LanguageDetector"),
    ],
)
def test_a_detector_that_cant_start_stops_the_hub(plugins: list[Plugin], reason: str) -> None:
    with pytest.raises(StartupError, match=reason):
        detector(plugins)


class Speech:
    sample_rate = 16_000

    async def transcribe(self, audio: object, among: Collection[str]) -> object:
        raise NotImplementedError

    def synthesize(self, text: str, language: str) -> object:
        raise NotImplementedError


def speech_plugin(name: str) -> Plugin:
    plugin = Plugin(name, config=KeyConfig)

    @plugin.provider
    def stt() -> SpeechToText:
        return Speech()  # type: ignore[return-value]

    @plugin.provider
    def tts() -> TextToSpeech:
        return Speech()  # type: ignore[return-value]

    return plugin


def test_speech_providers_start_for_voice() -> None:
    plugins = [speech_plugin("speech")]
    config = load(plugins, {}, {"LETTERS_API_KEY": "k"}, languages={"en"})
    assert isinstance(start_speech_to_text(plugins, config), Speech)
    assert isinstance(start_text_to_speech(plugins, config), Speech)


def test_a_speech_provider_without_its_key_names_the_key() -> None:
    plugins = [speech_plugin("speech")]
    config = load(plugins, {}, {}, languages={"en"})
    with pytest.raises(StartupError, match="speech to text speech is off: set LETTERS_API_KEY"):
        start_speech_to_text(plugins, config)


class Ears:
    def listen(self) -> Callable[[bytes], bool]:
        return bool


def test_a_voice_activity_detector_starts_for_voice_if_installed() -> None:
    plugin = Plugin("ears")

    @plugin.provider
    def vad() -> VoiceActivityDetector:
        return Ears()

    config = load([plugin], {}, {}, languages={"en"})
    assert isinstance(start_voice_activity_detector([plugin], config), Ears)
    with pytest.raises(
        StartupError,
        match=r"^no voice activity detector installed: install poltergeist-vad-silero$",
    ):
        start_voice_activity_detector([], load([], {}, {}, languages={"en"}))
