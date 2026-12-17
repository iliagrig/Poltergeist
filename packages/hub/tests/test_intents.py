import asyncio
from collections.abc import Sequence

import pytest
from pydantic import JsonValue

from felix_hub.application.arguments import Arguments
from felix_hub.application.intents import Intent, SemanticMatcher
from felix_protocol import CommandSpec

# Phrases point in set directions, so each test knows its similarities.
DIRECTIONS = {
    "what time is it": [1.0, 0.0, 0.0],
    "got the time?": [2.0, 0.2, 0.0],  # 0.99 to the clock; length doesn't matter
    "lights on": [0.0, 1.0, 0.0],
    "lights off": [0.0, 0.9, 0.436],  # 0.9 to "lights on"
    "switch the light": [0.0, 0.974, 0.225],  # 0.97 to both
    "set a timer": [0.0, 0.0, 1.0],
    "set a timer for 5 minutes": [0.0, 0.0, 1.0],
    "make me a sandwich": [0.6, 0.6, 0.53],  # 0.6 at most
}


class Compass:
    threshold = 0.9
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [DIRECTIONS[text] for text in texts]


class Minutes:
    """Reads "5 minutes" and nothing else, in English only."""

    def read(self, text: str, language: str) -> JsonValue | None:
        return "PT5M" if "5 minutes" in text and language == "en" else None


ARGUMENTS = Arguments({"duration": Minutes()})
DURATION: dict[str, JsonValue] = {"type": "string", "format": "duration"}
SPECS = [
    CommandSpec(name="clock.now", examples=("what time is it",)),
    CommandSpec(name="lights.on", examples=("lights on",)),
    CommandSpec(name="lights.off", examples=("lights off",)),
]
TIMER = CommandSpec(
    name="timers.start",
    examples=("set a timer",),
    args_schema={"properties": {"duration": DURATION}, "required": ["duration"]},
)
STOPWATCH = CommandSpec(
    name="stopwatch.start",
    examples=("set a timer",),
    args_schema={"properties": {"at": {"type": "integer"}}, "required": ["at"]},
)


def match(text: str, specs: Sequence[CommandSpec] = SPECS, language: str = "en") -> Intent | None:
    async def run() -> Intent | None:
        matcher = await SemanticMatcher.create(Compass(), specs, ARGUMENTS)
        return await matcher.match(text, language)

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("got the time?", "clock.now"),
        ("lights off", "lights.off"),
        ("make me a sandwich", None),  # below the threshold
        ("switch the light", None),  # no clear winner between on and off
    ],
)
def test_matches_only_a_near_and_clear_winner(text: str, command: str | None) -> None:
    assert match(text) == (Intent(command) if command else None)


def test_a_lone_command_has_no_runner_up() -> None:
    assert match("got the time?", SPECS[:1]) == Intent("clock.now")


def test_without_commands_nothing_matches() -> None:
    assert match("what time is it", []) is None


def test_a_command_gets_the_arguments_its_phrase_holds() -> None:
    assert match("set a timer for 5 minutes", [*SPECS, TIMER]) == Intent(
        "timers.start", {"duration": "PT5M"}
    )


@pytest.mark.parametrize(
    ("text", "language"), [("set a timer", "en"), ("set a timer for 5 minutes", "ru")]
)
def test_a_required_argument_missing_matches_nothing(text: str, language: str) -> None:
    assert match(text, [*SPECS, TIMER], language) is None


def test_a_command_whose_argument_no_parser_reads_is_left_out() -> None:
    """Its examples don't even compete: the timer has no runner-up."""
    assert match("set a timer for 5 minutes", [TIMER, STOPWATCH]) == Intent(
        "timers.start", {"duration": "PT5M"}
    )


@pytest.mark.parametrize(
    ("schema", "args"),
    [
        ({"properties": {"duration": DURATION}}, {"duration": "PT5M"}),
        (
            {"properties": {"duration": {"anyOf": [DURATION, {"type": "null"}]}}},
            {"duration": "PT5M"},
        ),
        ({"properties": {"duration": DURATION, "label": {"type": "string"}}}, {"duration": "PT5M"}),
    ],
    ids=["plain", "optional", "one without a parser"],
)
def test_optional_arguments_are_read_when_the_phrase_holds_them(
    schema: dict[str, JsonValue], args: dict[str, JsonValue]
) -> None:
    spec = CommandSpec(name="timers.start", args_schema=schema)
    assert ARGUMENTS.read("for 5 minutes", spec, "en") == args
    assert ARGUMENTS.read("for a while", spec, "en") == {}


def test_ranked_lists_every_command_closest_first() -> None:
    async def run() -> list[tuple[str, float]]:
        return await (await SemanticMatcher.create(Compass(), SPECS, ARGUMENTS)).ranked(
            "lights off"
        )

    assert [(command, round(score, 2)) for command, score in asyncio.run(run())] == [
        ("lights.off", 1.0),
        ("lights.on", 0.9),
        ("clock.now", 0.0),
    ]
