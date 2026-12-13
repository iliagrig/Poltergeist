import pytest
from pydantic import TypeAdapter, ValidationError

from poltergeist_protocol import Actor, CommandSpec, Failed, Outcome, Succeeded

outcome = TypeAdapter[Outcome](Outcome)


@pytest.mark.parametrize(
    "sent",
    [Succeeded(result={"time": "2026-12-13T14:05:00Z"}), Failed(code="not_found", message="No.")],
)
def test_outcome_survives_json(sent: Succeeded | Failed) -> None:
    assert outcome.validate_json(outcome.dump_json(sent)) == sent


def test_outcome_status_picks_the_type() -> None:
    parsed = outcome.validate_json('{"status": "failed", "code": "busy", "message": "Later."}')
    assert isinstance(parsed, Failed)


@pytest.mark.parametrize("name", ["clock", "Clock.now", "clock.now.later", "clock-skill.now"])
def test_command_name_is_plugin_dot_command(name: str) -> None:
    with pytest.raises(ValidationError):
        CommandSpec(name=name)


def test_actor_without_user_is_anonymous() -> None:
    assert Actor(node="cli").user is None
