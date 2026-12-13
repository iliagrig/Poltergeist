"""Fakes for testing plugins without a hub."""

from dataclasses import dataclass, field

from poltergeist_protocol import Actor


@dataclass(frozen=True)
class FakeContext:
    actor: Actor = field(default_factory=lambda: Actor(node="test"))
