import asyncio
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import JsonValue, ValidationError

import felix_skill_weather as weather
from felix_sdk import CommandError
from felix_sdk.testing import FakeContext
from felix_skill_weather import CONDITIONS, NO_PLACE, UNAVAILABLE, WeatherConfig, plugin

VIENNA = ZoneInfo("Europe/Vienna")


@dataclass
class FakeOpenMeteo:
    """Answers as Open-Meteo did on 2026-12-17, with the days moved to the asked zone's today."""

    temperature: float = 2.5
    code: int = 3
    day: tuple[int, float, float, int] = (61, 1.5, 7.4, 60)
    """Every day's code, low, high and chance; the last lacks the chance, as Open-Meteo's."""
    status: int = 200
    body: bytes | None = None
    error: httpx.HTTPError | None = None
    drops: int = 0
    """Connects to drop first."""
    requests: list[httpx.Request] = field(default_factory=list)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error:
            raise self.error
        if len(self.requests) <= self.drops:
            raise httpx.ConnectTimeout("dropped")
        if self.status != 200:
            return httpx.Response(self.status, json={"error": True, "reason": "Invalid timezone"})
        if self.body is not None:
            return httpx.Response(200, content=self.body)
        zone = request.url.params["timezone"]
        now = datetime.now(UTC if zone == "auto" else ZoneInfo(zone)).replace(tzinfo=None)
        days = [now.date() + timedelta(days=n) for n in range(-1, 16)]
        code, low, high, chance = self.day
        return httpx.Response(
            200,
            json={
                "latitude": 48.201187,
                "longitude": 16.325958,
                "timezone": zone,
                "current_units": {"temperature_2m": "°C", "weather_code": "wmo code"},
                "current": {
                    "time": now.isoformat(timespec="minutes"),
                    "interval": 900,
                    "temperature_2m": self.temperature,
                    "weather_code": self.code,
                },
                "daily": {
                    "time": [day.isoformat() for day in days],
                    "weather_code": [code] * len(days),
                    "temperature_2m_min": [low] * len(days),
                    "temperature_2m_max": [high] * len(days),
                    "precipitation_probability_max": [chance] * (len(days) - 1) + [None],
                },
            },
        )


def forecast(
    fake: FakeOpenMeteo,
    monkeypatch: pytest.MonkeyPatch,
    args: JsonValue = None,
    *,
    home: tzinfo = VIENNA,
    config: WeatherConfig | None = None,
) -> JsonValue:
    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(fake.handle))

    monkeypatch.setattr(weather, "_client", client)
    command = plugin.commands["weather.forecast"].configured(config or WeatherConfig())
    return asyncio.run(command.run(FakeContext(zone=home), args or {}))


def today(zone: tzinfo = VIENNA) -> date:
    return datetime.now(zone).date()


def test_without_a_day_it_tells_the_weather_now_at_home(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpenMeteo(temperature=2.5, code=3)
    assert forecast(fake, monkeypatch) == {
        "kind": "weather_now",
        "temperature": 3,
        "condition": "overcast",
        "precipitation_chance": 60,
        "zone": None,
    }
    [request] = fake.requests
    assert dict(request.url.params) == {
        "latitude": "48.2167",
        "longitude": "16.3333",
        "current": "temperature_2m,weather_code",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
        "timezone": "Europe/Vienna",
        "past_days": "1",
        "forecast_days": "16",
    }


def test_a_day_in_a_city_is_asked_at_its_coordinates_in_its_zone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeOpenMeteo(day=(95, -2.5, 4.49, 70))
    tomorrow = today() + timedelta(days=1)
    reply = forecast(fake, monkeypatch, {"day": tomorrow.isoformat(), "zone": "Asia/Tokyo"})
    assert reply == {
        "kind": "weather_on",
        "date": tomorrow.isoformat(),
        "low": -2,
        "high": 4,
        "condition": "thunderstorm",
        "precipitation_chance": 70,
        "zone": "Asia/Tokyo",
    }
    params = fake.requests[0].url.params
    assert (params["latitude"], params["longitude"], params["timezone"]) == (
        "35.6544",
        "139.7447",
        "Asia/Tokyo",
    )


def test_the_homes_today_is_found_where_it_is_already_tomorrow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pago_pago = ZoneInfo("Pacific/Pago_Pago")  # 25 hours behind Kiritimati
    reply = forecast(
        FakeOpenMeteo(),
        monkeypatch,
        {"day": today(pago_pago).isoformat(), "zone": "Pacific/Kiritimati"},
        home=pago_pago,
    )
    assert isinstance(reply, dict)
    assert reply["kind"] == "weather_on"


def test_a_past_day_has_no_forecast_and_asks_nobody(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpenMeteo()
    yesterday = today() - timedelta(days=1)
    reply = forecast(fake, monkeypatch, {"day": yesterday.isoformat()})
    assert reply == {"kind": "no_forecast", "date": yesterday.isoformat()}
    assert not fake.requests


@pytest.mark.parametrize("ahead", [15, 16, 140])
def test_a_day_past_the_forecast_has_none(monkeypatch: pytest.MonkeyPatch, ahead: int) -> None:
    day = today() + timedelta(days=ahead)
    reply = forecast(FakeOpenMeteo(), monkeypatch, {"day": day.isoformat()})
    assert reply == {"kind": "no_forecast", "date": day.isoformat()}


def test_settings_coordinates_beat_the_zones_city(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpenMeteo()
    forecast(fake, monkeypatch, config=WeatherConfig(latitude=48.3, longitude=16.4))
    params = fake.requests[0].url.params
    assert (params["latitude"], params["longitude"], params["timezone"]) == (
        "48.3",
        "16.4",
        "Europe/Vienna",
    )


def test_a_home_zone_without_a_city_needs_coordinates(monkeypatch: pytest.MonkeyPatch) -> None:
    system = timezone(timedelta(hours=1))
    with pytest.raises(CommandError, match=r"hub\.timezone.*latitude and longitude") as failed:
        forecast(FakeOpenMeteo(), monkeypatch, home=system)
    assert failed.value.code == NO_PLACE
    fake = FakeOpenMeteo()
    forecast(fake, monkeypatch, home=system, config=WeatherConfig(latitude=48.3, longitude=16.4))
    assert fake.requests[0].url.params["timezone"] == "auto"


@pytest.mark.parametrize(
    ("fake", "why"),
    [
        (FakeOpenMeteo(status=400), r"400.*Invalid timezone"),
        (FakeOpenMeteo(error=httpx.ReadTimeout("timed out")), "didn't answer"),
        (FakeOpenMeteo(body=b'{"current": {}}'), "unlike before"),
        (FakeOpenMeteo(code=42), "unknown WMO weather code 42"),
    ],
)
def test_open_meteo_failing_is_a_failure_with_its_reason(
    monkeypatch: pytest.MonkeyPatch, fake: FakeOpenMeteo, why: str
) -> None:
    with pytest.raises(CommandError, match=why) as failed:
        forecast(fake, monkeypatch)
    assert failed.value.code == UNAVAILABLE


@pytest.mark.parametrize(
    ("code", "condition"),
    [
        (0, "clear"),
        (1, "clear"),
        (2, "partly_cloudy"),
        (48, "fog"),
        (56, "drizzle"),
        (66, "rain"),
        (81, "rain"),
        (86, "snow"),
        (99, "thunderstorm"),
    ],
)
def test_wmo_codes_become_conditions(code: int, condition: str) -> None:
    assert CONDITIONS[code] == condition


def test_every_wmo_code_open_meteo_gives_has_a_condition() -> None:
    # https://open-meteo.com/en/docs: "WMO Weather interpretation codes"
    given = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77}
    given |= {80, 81, 82, 85, 86, 95, 96, 99}
    assert CONDITIONS.keys() == given


def test_latitude_and_longitude_go_together() -> None:
    with pytest.raises(ValidationError, match="go together"):
        WeatherConfig(latitude=48.3)


def test_a_dropped_connect_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpenMeteo(drops=2)
    assert isinstance(forecast(fake, monkeypatch), dict)
    assert len(fake.requests) == weather.CONNECTS


def test_connects_all_dropped_are_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeOpenMeteo(drops=weather.CONNECTS)
    with pytest.raises(CommandError, match="didn't answer"):
        forecast(fake, monkeypatch)
    assert len(fake.requests) == weather.CONNECTS
