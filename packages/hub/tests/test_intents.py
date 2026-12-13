import asyncio
from collections.abc import Sequence

import pytest

from poltergeist_hub.application.intents import Intent, SemanticMatcher
from poltergeist_protocol import CommandSpec

# Phrases point in set directions, so each test knows its similarities.
DIRECTIONS = {
    "what time is it": [1.0, 0.0, 0.0],
    "got the time?": [2.0, 0.2, 0.0],  # 0.99 to the clock; length doesn't matter
    "lights on": [0.0, 1.0, 0.0],
    "lights off": [0.0, 0.9, 0.436],  # 0.9 to "lights on"
    "switch the light": [0.0, 0.974, 0.225],  # 0.97 to both
    "set a timer": [0.0, 0.0, 1.0],
    "make me a sandwich": [0.6, 0.6, 0.53],  # 0.6 at most
}


class Compass:
    threshold = 0.9
    margin = 0.05

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [DIRECTIONS[text] for text in texts]


SPECS = [
    CommandSpec(name="clock.now", examples=("what time is it",)),
    CommandSpec(name="lights.on", examples=("lights on",)),
    CommandSpec(name="lights.off", examples=("lights off",)),
    CommandSpec(
        name="timers.start",
        examples=("set a timer",),
        args_schema={"properties": {"minutes": {"type": "integer"}}, "required": ["minutes"]},
    ),
]


def match(text: str, specs: Sequence[CommandSpec] = SPECS) -> Intent | None:
    async def run() -> Intent | None:
        return await (await SemanticMatcher.create(Compass(), specs)).match(text)

    return asyncio.run(run())


@pytest.mark.parametrize(
    ("text", "command"),
    [
        ("got the time?", "clock.now"),
        ("lights off", "lights.off"),
        ("make me a sandwich", None),  # below the threshold
        ("switch the light", None),  # no clear winner between on and off
        ("set a timer", None),  # needs arguments, so not matched yet
    ],
)
def test_matches_only_a_near_and_clear_winner(text: str, command: str | None) -> None:
    assert match(text) == (Intent(command) if command else None)


def test_a_lone_command_has_no_runner_up() -> None:
    assert match("got the time?", SPECS[:1]) == Intent("clock.now")


def test_without_commands_nothing_matches() -> None:
    assert match("what time is it", []) is None


def test_ranked_lists_every_command_closest_first() -> None:
    async def run() -> list[tuple[str, float]]:
        return await (await SemanticMatcher.create(Compass(), SPECS[:3])).ranked("lights off")

    assert [(command, round(score, 2)) for command, score in asyncio.run(run())] == [
        ("lights.off", 1.0),
        ("lights.on", 0.9),
        ("clock.now", 0.0),
    ]
