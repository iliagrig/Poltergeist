from typing import Any
from zoneinfo import ZoneInfo

import pytest

from poltergeist_hub.application.config import address, json_schema, load
from poltergeist_runtime.config import ConfigError
from poltergeist_sdk import Plugin

LANGUAGES = {"en", "ru"}


def test_a_file_sets_the_hub_and_its_voice() -> None:
    data = {"hub": {"language": "ru", "timezone": "Europe/Vienna"}, "voice": {"pause": 0.8}}
    config = load([Plugin("clock")], data, {}, languages=LANGUAGES)
    assert (config.hub.language, config.hub.zone) == ("ru", ZoneInfo("Europe/Vienna"))
    assert config.voice.pause == 0.8
    assert config.plugins == {"clock": None}


def test_the_hubs_settings_left_out_take_their_defaults() -> None:
    config = load([], {}, {}, languages=LANGUAGES)
    assert (config.hub.language, config.hub.zone, config.voice.pause) == ("en", None, 0.5)
    assert address(config.hub.listen) == ("127.0.0.1", 8765)


@pytest.mark.parametrize(
    ("listen", "where"),
    [
        ("localhost:9000", ("localhost", 9000)),
        ("127.0.0.2:8765", ("127.0.0.2", 8765)),
        ("[::1]:8765", ("::1", 8765)),
    ],
)
def test_the_hub_listens_on_a_loopback_address(listen: str, where: tuple[str, int]) -> None:
    config = load([], {"hub": {"listen": listen}}, {}, languages=LANGUAGES)
    assert address(config.hub.listen) == where


@pytest.mark.parametrize(
    ("data", "problem"),
    [
        ({"hub": {"lanuage": "ru"}}, "hub.lanuage: unknown setting"),
        ({"hub": {"language": "Russian"}}, "hub.language: string should match pattern"),
        ({"hub": {"timezone": "Mars/Base"}}, "hub.timezone: unknown time zone 'Mars/Base'"),
        ({"hub": {"language": "xx"}}, "hub.language: no language pack for 'xx'; there are en, ru"),
        ({"hub": "ru"}, "hub: input should be a valid dictionary"),
        ({"hub": {"listen": "0.0.0.0:8765"}}, "hub.listen: 0.0.0.0 isn't loopback: until node"),
        ({"hub": {"listen": "[::]:8765"}}, "hub.listen: :: isn't loopback"),
        ({"hub": {"listen": "pi.local:8765"}}, "hub.listen: pi.local isn't loopback"),
        ({"hub": {"listen": "8765"}}, "hub.listen: '8765' isn't host:port"),
        ({"hub": {"listen": "127.0.0.1:0"}}, "hub.listen: no port 0"),
        ({"voice": {"pause": 500}}, "voice.pause: input should be less than or equal to 5"),
        ({"voice": {"paus": 1}}, "voice.paus: unknown setting"),
        ({"version": 2}, "version: this hub reads version 1, not 2"),
        ({"langauge": "ru"}, "langauge: unknown setting"),
    ],
)
def test_a_wrong_setting_is_named_with_the_reason(data: dict[str, Any], problem: str) -> None:
    with pytest.raises(ConfigError) as error:
        load([], data, {}, languages=LANGUAGES)
    [found] = error.value.problems
    assert found.startswith(problem)


def test_the_schema_holds_the_hubs_tables() -> None:
    schema = json_schema([Plugin("clock")])
    assert schema["properties"].keys() == {"version", "hub", "voice", "providers", "plugins"}
    assert schema["$defs"]["HubConfig"]["properties"].keys() == {"language", "timezone", "listen"}
    assert schema["$defs"]["VoiceConfig"]["properties"].keys() == {"pause"}
