from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from felix_protocol import REPLY_KINDS, Calculated, CurrentTime, Reply, TimerStarted, WeatherOn


def kind_of(reply: type[Reply]) -> object:
    return reply.model_fields["kind"].default


def test_every_kind_is_listed_once() -> None:
    assert set(REPLY_KINDS) == set(Reply.__subclasses__())
    assert len({kind_of(reply) for reply in REPLY_KINDS}) == len(REPLY_KINDS)


@pytest.mark.parametrize("reply", REPLY_KINDS)
def test_kind_is_snake_case(reply: type[Reply]) -> None:
    assert isinstance(kind := kind_of(reply), str)
    assert kind.isidentifier()
    assert kind == kind.lower()


def test_kind_survives_json() -> None:
    sent = CurrentTime(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC))
    assert sent.model_dump(mode="json") == {"kind": "current_time", "time": "2026-12-13T13:05:00Z"}
    assert CurrentTime.model_validate_json(sent.model_dump_json()) == sent


def test_a_duration_travels_as_iso_8601() -> None:
    sent = TimerStarted(duration=timedelta(hours=1, minutes=30))
    assert sent.model_dump(mode="json") == {"kind": "timer_started", "duration": "PT1H30M"}
    assert TimerStarted.model_validate_json(sent.model_dump_json()) == sent


def test_time_needs_an_offset() -> None:
    with pytest.raises(ValidationError):
        CurrentTime(time=datetime(2026, 12, 13, 13, 5))  # noqa: DTZ001 - the point of the test


def test_subclass_adds_fields_and_keeps_the_kind() -> None:
    class WorldTime(CurrentTime, frozen=True):
        city: str

    sent = WorldTime(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC), city="Tokyo")
    assert CurrentTime.model_validate(sent.model_dump(mode="json")).kind == "current_time"


def test_a_result_travels_with_every_digit() -> None:
    sent = Calculated(expression="100/3", result=Decimal("33.33"), approximate=True)
    assert sent.model_dump(mode="json") == {
        "kind": "calculated",
        "expression": "100 / 3",
        "result": "33.33",
        "approximate": True,
    }
    assert Calculated.model_validate_json(sent.model_dump_json()) == sent


def test_weather_at_home_travels_without_a_zone() -> None:
    sent = WeatherOn(
        date=date(2026, 12, 18), low=2, high=7, condition="rain", precipitation_chance=60
    )
    assert sent.model_dump(mode="json")["zone"] is None
    assert WeatherOn.model_validate_json(sent.model_dump_json()) == sent


@pytest.mark.parametrize(("condition", "chance"), [("sunny", 0), ("clear", 101), ("clear", -1)])
def test_weather_takes_only_known_conditions_and_percents(condition: str, chance: int) -> None:
    with pytest.raises(ValidationError):
        WeatherOn.model_validate(
            {
                "date": "2026-12-18",
                "low": 2,
                "high": 7,
                "condition": condition,
                "precipitation_chance": chance,
            }
        )
