import asyncio
from datetime import UTC, datetime, timedelta, timezone, tzinfo

import pytest
from pydantic import JsonValue

from felix_sdk.testing import FakeContext
from felix_skill_clock import now, plugin


def test_now_is_the_current_instant() -> None:
    assert abs(asyncio.run(now()).time - datetime.now(UTC)) < timedelta(seconds=1)


def test_now_returns_a_reply_kind() -> None:
    result = asyncio.run(plugin.commands["clock.now"].run(FakeContext(), None))
    assert isinstance(result, dict)
    assert result["kind"] == "current_time"


def run(command: str, args: JsonValue = None, zone: tzinfo = UTC) -> JsonValue:
    return asyncio.run(plugin.commands[command].run(FakeContext(zone=zone), args))


def test_without_a_day_the_date_is_today_at_home() -> None:
    kiritimati = timezone(timedelta(hours=14))  # a day ahead of most of the world
    assert run("clock.date", {}, zone=kiritimati) == {
        "kind": "weekday_of",
        "date": datetime.now(kiritimati).date().isoformat(),
    }


def test_the_date_is_the_one_asked() -> None:
    reply = run("clock.date", {"day": "2027-05-09"})
    assert reply == {"kind": "weekday_of", "date": "2027-05-09"}


@pytest.mark.parametrize("days", [0, 143, -5])
def test_days_until_counts_either_way(days: int) -> None:
    day = datetime.now(UTC).date() + timedelta(days=days)
    reply = run("clock.days_until", {"day": day.isoformat()})
    assert reply == {"kind": "days_until", "date": day.isoformat(), "days": abs(days)}


def test_time_in_a_city_is_now_in_its_zone() -> None:
    reply = run("clock.time_in", {"zone": "Asia/Tokyo"})
    assert isinstance(reply, dict)
    assert reply["zone"] == "Asia/Tokyo"
    assert isinstance(reply["time"], str)
    assert abs(datetime.fromisoformat(reply["time"]) - datetime.now(UTC)) < timedelta(seconds=1)


def test_time_in_asks_for_a_zone() -> None:
    schema = plugin.commands["clock.time_in"].spec.args_schema
    assert schema
    assert schema["properties"] == {
        "zone": {"format": "zoneinfo", "title": "Zone", "type": "string"}
    }
