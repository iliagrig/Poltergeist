from collections.abc import Sequence
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel, SecretStr

from poltergeist_hub.application.config import ConfigError, json_schema, load, port_key
from poltergeist_sdk import Embedder, Plugin, secret

ENV = {"LETTERS_API_KEY": "sk-test-123"}
LANGUAGES = {"en", "ru"}


class Letters:
    threshold = 0.9
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [[float(len(text))] for text in texts]


class LettersConfig(BaseModel):
    threshold: float = 0.8
    api_key: SecretStr = secret("LETTERS_API_KEY")


class WeatherConfig(BaseModel):
    city: str


def plugins() -> list[Plugin]:
    letters = Plugin("letters", config=LettersConfig)

    @letters.provider
    def embedder() -> Embedder:
        return Letters()

    return [Plugin("clock"), letters, Plugin("weather", config=WeatherConfig)]


def problems(data: dict[str, Any], env: dict[str, str] = ENV) -> tuple[str, ...]:
    with pytest.raises(ConfigError) as error:
        load(plugins(), data, env, languages=LANGUAGES)
    return error.value.problems


WEATHER = {"weather": {"city": "Vienna"}}


def test_a_file_sets_the_hub_and_each_plugin() -> None:
    data = {
        "version": 1,
        "hub": {"language": "ru", "timezone": "Europe/Vienna"},
        "voice": {"pause": 0.8},
        "providers": {"embedder": ["letters"]},
        "plugins": {"letters": {"threshold": 0.5}, **WEATHER},
    }
    config = load(plugins(), data, ENV, languages=LANGUAGES)
    assert config.hub.language == "ru"
    assert config.hub.zone == ZoneInfo("Europe/Vienna")
    assert config.voice.pause == 0.8
    assert config.providers == {"embedder": ("letters",)}
    assert config.plugins == {
        "clock": None,
        "letters": LettersConfig(threshold=0.5, api_key=SecretStr("sk-test-123")),
        "weather": WeatherConfig(city="Vienna"),
    }


def test_settings_left_out_take_their_defaults() -> None:
    config = load(plugins(), {"plugins": WEATHER}, ENV, languages=LANGUAGES)
    assert (config.hub.language, config.hub.zone) == ("en", None)
    assert config.voice.pause == 0.5
    assert config.plugins["letters"] == LettersConfig(api_key=SecretStr("sk-test-123"))


def test_a_disabled_plugin_is_left_out_and_unchecked() -> None:
    data = {"plugins": {"weather": {"enabled": False}, "letters": {"enabled": False}}}
    assert load(plugins(), data, {}, languages=LANGUAGES).plugins.keys() == {"clock"}


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"hub": {"lanuage": "ru"}}, "hub.lanuage: unknown setting"),
        ({"hub": {"language": "Russian"}}, "hub.language: string should match pattern"),
        ({"hub": {"timezone": "Mars/Base"}}, "hub.timezone: unknown time zone 'Mars/Base'"),
        ({"hub": {"language": "xx"}}, "hub.language: no language pack for 'xx'; there are en, ru"),
        ({"hub": "ru"}, "hub: input should be a valid dictionary"),
        ({"voice": {"pause": 500}}, "voice.pause: input should be less than or equal to 5"),
        ({"voice": {"paus": 1}}, "voice.paus: unknown setting"),
        ({"version": 2}, "version: this hub reads version 1, not 2"),
        ({"langauge": "ru"}, "langauge: unknown setting"),
        ({"plugins": {"nope": {}}}, "plugins.nope: no such plugin installed"),
        ({"plugins": {"clock": {"city": "Vienna"}}}, "plugins.clock.city: unknown setting"),
        ({"plugins": {"clock": {"enabled": "no"}}}, "plugins.clock.enabled: true or false"),
        ({"plugins": {"letters": {"threshold": "high"}}}, "plugins.letters.threshold: input"),
        ({"providers": {"tts": ["letters"]}}, "providers.tts: unknown port; known: embedder"),
        ({"providers": {"embedder": "letters"}}, "providers.embedder: a list of plugin names"),
        (
            {"providers": {"embedder": ["clock"]}},
            "providers.embedder: clock isn't an enabled plugin providing Embedder",
        ),
    ],
)
def test_a_wrong_setting_is_named_with_the_reason(data: dict[str, Any], problem: str) -> None:
    data.setdefault("plugins", {}).update(WEATHER)
    [found] = problems(data)
    assert found.startswith(problem)


def test_a_required_setting_must_be_set() -> None:
    assert problems({}) == ("plugins.weather.city: required",)


def test_a_secret_comes_only_from_the_environment() -> None:
    data = {"plugins": {"letters": {"api_key": "sk-test-123"}, **WEATHER}}
    assert problems(data) == (
        "plugins.letters.api_key: secrets go in the environment or .env, as LETTERS_API_KEY",
    )


def test_a_missing_key_turns_its_plugin_off() -> None:
    data = {"providers": {"embedder": ["letters"]}, "plugins": WEATHER}
    config = load(plugins(), data, {}, languages=LANGUAGES)
    assert config.plugins.keys() == {"clock", "weather"}
    assert config.off == {"letters": "set LETTERS_API_KEY in the environment or .env"}
    assert config.providers == {"embedder": ("letters",)}


def test_a_plugin_without_its_key_still_has_its_settings_checked() -> None:
    data = {"plugins": {"letters": {"threshold": "high"}, **WEATHER}}
    [found] = problems(data, env={})
    assert found.startswith("plugins.letters.threshold: input")


def test_every_problem_is_found_at_once() -> None:
    data = {"version": 2, "hub": {"lanuage": "ru"}}
    assert problems(data) == (
        "version: this hub reads version 1, not 2",
        "hub.lanuage: unknown setting",
        "plugins.weather.city: required",
    )


def test_the_schema_describes_the_file_without_secrets() -> None:
    schema = json_schema(plugins())
    defs = schema["$defs"]
    tables = schema["properties"]["plugins"]["properties"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["providers"]["properties"] == {
        "embedder": {"type": "array", "items": {"enum": ["letters"]}}
    }
    letters = defs[tables["letters"]["$ref"].removeprefix("#/$defs/")]
    assert letters["properties"].keys() == {"enabled", "threshold"}
    assert letters["additionalProperties"] is False
    assert defs["HubConfig"]["properties"].keys() == {"language", "timezone"}
    assert defs["VoiceConfig"]["properties"].keys() == {"pause"}


class SpeechToText:
    pass


def test_a_port_is_keyed_in_snake_case() -> None:
    assert (port_key(Embedder), port_key(SpeechToText)) == ("embedder", "speech_to_text")
