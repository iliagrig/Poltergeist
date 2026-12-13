import asyncio
from dataclasses import dataclass

import pytest

from poltergeist_hub.adapters.exact_matcher import ExactMatcher
from poltergeist_hub.adapters.plugins import load_plugins
from poltergeist_hub.adapters.replies import load_templates
from poltergeist_hub.application.assistant import DONE, FAILED, NOT_UNDERSTOOD
from poltergeist_hub.application.intents import Intent
from poltergeist_protocol import CommandSpec
from poltergeist_sdk import Plugin

NOW = CommandSpec(name="clock.now", examples=("What's the time?", "what time is it"))


@pytest.mark.parametrize(
    "text",
    [
        "what time is it",
        "  What TIME is it?!",
        "whats the time",
        "what\N{RIGHT SINGLE QUOTATION MARK}s the time",
    ],
)
def test_exact_matcher_ignores_case_and_punctuation(text: str) -> None:
    assert asyncio.run(ExactMatcher([NOW]).match(text)) == Intent("clock.now")


def test_exact_matcher_doesnt_guess() -> None:
    assert asyncio.run(ExactMatcher([NOW]).match("what time is it in Tokyo")) is None


def test_two_commands_cant_share_an_example() -> None:
    later = CommandSpec(name="clock.later", examples=("what time is it",))
    with pytest.raises(ValueError, match="share"):
        ExactMatcher([NOW, later])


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


def test_templates_cover_every_reply_the_hub_gives() -> None:
    clock = Plugin("clock")
    templates = load_templates([clock], "en")
    assert {NOT_UNDERSTOOD, DONE, FAILED} <= templates.keys()
