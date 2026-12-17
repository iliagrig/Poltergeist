"""Tells the weather now or on a day, at home or in a city.

Weather data by [Open-Meteo.com](https://open-meteo.com), CC BY 4.0.
See docs/architecture/weather.md.
"""

import asyncio
import datetime as dt
import math
import re
from collections.abc import Mapping
from datetime import tzinfo
from functools import cache
from importlib.resources import files
from typing import NamedTuple, Self
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator

from felix_sdk import CommandError, Condition, Context, NoForecast, Plugin, WeatherNow, WeatherOn

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
DAYS_AHEAD = 16
"""Today and 15 more: all Open-Meteo forecasts."""
TIMEOUT = 5.0
"""Seconds: a later answer is too late for a spoken question."""
CONNECT_TIMEOUT = 1.0
"""Seconds: Open-Meteo connects in 0.05 s, yet from some networks drops one connect in three."""
CONNECTS = 3
UNAVAILABLE = "unavailable"
NO_PLACE = "no_place"

_CODES: Mapping[Condition, tuple[int, ...]] = {
    "clear": (0, 1),
    "partly_cloudy": (2,),
    "overcast": (3,),
    "fog": (45, 48),
    "drizzle": (51, 53, 55, 56, 57),
    "rain": (61, 63, 65, 66, 67, 80, 81, 82),
    "snow": (71, 73, 75, 77, 85, 86),
    "thunderstorm": (95, 96, 99),
}
CONDITIONS: Mapping[int, Condition] = {
    code: condition for condition, codes in _CODES.items() for code in codes
}
"""The condition of each WMO weather code Open-Meteo gives."""
_ISO_6709 = re.compile(r"([+-]\d{2})(\d{2})(\d{2})?([+-]\d{3})(\d{2})(\d{2})?")


class WeatherConfig(BaseModel):
    latitude: float | None = Field(
        default=None, ge=-90, le=90, description="Home's, if not the city of hub.timezone"
    )
    longitude: float | None = Field(default=None, ge=-180, le=180, description="Home's")
    url: str = Field(
        default=OPEN_METEO, description="Open-Meteo's forecast API: a paid plan's or your own"
    )

    @model_validator(mode="after")
    def _both_or_neither(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude go together")
        return self


plugin = Plugin("weather", config=WeatherConfig)


class Forecast(BaseModel):
    day: dt.date | None = None
    """None: now. One command for both, as «какая погода» and «какая погода завтра» sound alike."""
    zone: ZoneInfo | None = None
    """None: home. A place's weather is its zone city's."""


@plugin.command(
    examples=[
        "what's the weather",
        "what's the weather like tomorrow",
        "will it rain on Friday",
        "what's the weather in Tokyo",
        "what's the forecast for tomorrow",
        "how cold is it outside",
        # Russian ones catch more Russian eval phrases, with none wrong.
        "какая погода",
        "какая погода будет завтра",
        "будет ли дождь",
        "какая погода в Токио",
        "пойдёт ли завтра снег",
        "сколько градусов на улице",
    ]
)
async def forecast(
    which: Forecast, config: WeatherConfig, ctx: Context
) -> WeatherNow | WeatherOn | NoForecast:
    """Tell the weather now or on a day, at home or in a city or country."""
    if which.day is not None and which.day < dt.datetime.now(ctx.zone).date():
        return NoForecast(date=which.day)
    latitude, longitude = _coordinates(which.zone, config, ctx.zone)
    zone = which.zone or ctx.zone
    response = await _forecast(
        config.url, latitude, longitude, zone.key if isinstance(zone, ZoneInfo) else "auto"
    )
    if which.day is None:
        today = response.daily.on(response.current.time.date())
        if today is None:
            raise CommandError(UNAVAILABLE, "Open-Meteo has no forecast for today")
        return WeatherNow(
            temperature=_degrees(response.current.temperature_2m),
            condition=_condition(response.current.weather_code),
            precipitation_chance=today.chance,
            zone=which.zone,
        )
    day = response.daily.on(which.day)
    if day is None:
        return NoForecast(date=which.day)
    return WeatherOn(
        date=which.day,
        low=_degrees(day.low),
        high=_degrees(day.high),
        condition=_condition(day.code),
        precipitation_chance=day.chance,
        zone=which.zone,
    )


class _Day(NamedTuple):
    code: int
    low: float
    high: float
    chance: int


class _Current(BaseModel):
    time: dt.datetime
    """The place's own, without an offset."""
    temperature_2m: float
    weather_code: int


class _Daily(BaseModel):
    time: list[dt.date]
    weather_code: list[int | None]
    temperature_2m_min: list[float | None]
    temperature_2m_max: list[float | None]
    precipitation_probability_max: list[int | None]

    def on(self, day: dt.date) -> _Day | None:
        """None for a day Open-Meteo lacks, or lacks a value of: the last may miss the chance."""
        if day not in self.time:
            return None
        i = self.time.index(day)
        code, low, high = (
            self.weather_code[i],
            self.temperature_2m_min[i],
            self.temperature_2m_max[i],
        )
        chance = self.precipitation_probability_max[i]
        if code is None or low is None or high is None or chance is None:
            return None
        return _Day(code, low, high, chance)


class _Response(BaseModel):
    current: _Current
    daily: _Daily


def _client() -> httpx.AsyncClient:
    """A new connection each time: questions about the weather come minutes apart."""
    return httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT, connect=CONNECT_TIMEOUT))


async def _forecast(url: str, latitude: float, longitude: float, zone: str) -> _Response:
    """Now and every day from yesterday, the place's days in its `zone`.

    Yesterday too, as the home's today may be yesterday there.
    """
    params: dict[str, str | int | float] = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,weather_code",
        "daily": "weather_code,temperature_2m_min,temperature_2m_max,precipitation_probability_max",
        "timezone": zone,
        "past_days": 1,
        "forecast_days": DAYS_AHEAD,
    }
    try:
        async with asyncio.timeout(TIMEOUT), _client() as http:
            response = await _get(http, url, params)
    except (httpx.HTTPError, TimeoutError) as error:
        raise CommandError(UNAVAILABLE, f"Open-Meteo didn't answer: {error!r}") from error
    if response.is_error:
        raise CommandError(
            UNAVAILABLE, f"Open-Meteo refused: {response.status_code} {response.text}"
        )
    try:
        return _Response.model_validate_json(response.content)
    except ValidationError as error:
        raise CommandError(UNAVAILABLE, f"Open-Meteo answered unlike before: {error}") from error


async def _get(
    http: httpx.AsyncClient, url: str, params: Mapping[str, str | int | float]
) -> httpx.Response:
    """Connecting again if a connect is dropped."""
    for _ in range(CONNECTS - 1):
        try:
            return await http.get(url, params=params)
        except httpx.ConnectError, httpx.ConnectTimeout:
            continue
    return await http.get(url, params=params)


def _coordinates(zone: ZoneInfo | None, config: WeatherConfig, home: tzinfo) -> tuple[float, float]:
    """The zone city's; for home, the settings' if they give them."""
    if zone is not None:
        if (place := _cities().get(zone.key)) is None:
            raise CommandError(NO_PLACE, f"tzdata has no city for {zone.key}")
        return place
    if config.latitude is not None and config.longitude is not None:
        return config.latitude, config.longitude
    if isinstance(home, ZoneInfo) and (place := _cities().get(home.key)):
        return place
    raise CommandError(
        NO_PLACE,
        f"the home's zone {home} has no city: set hub.timezone to one, such as Europe/Vienna, "
        "or [plugins.weather] latitude and longitude",
    )


@cache
def _cities() -> Mapping[str, tuple[float, float]]:
    """Each zone city's coordinates, from tzdata, which zoneinfo reads too."""
    folder = files("tzdata") / "zoneinfo"
    cities = {}
    for table in ("zone.tab", "zone1970.tab"):  # zone1970's own zones win
        for line in (folder / table).read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                _, where, zone, *_ = line.split("\t")
                cities[zone] = _iso_6709(where)
    return cities


def _iso_6709(where: str) -> tuple[float, float]:
    """«+4813+01620»: 48°13' N, 16°20' E."""
    match = _ISO_6709.fullmatch(where)
    if match is None:
        raise ValueError(f"not ISO 6709 coordinates: {where!r}")
    return _angle(*match.group(1, 2, 3)), _angle(*match.group(4, 5, 6))


def _angle(degrees: str, minutes: str, seconds: str | None) -> float:
    size = abs(int(degrees)) + int(minutes) / 60 + int(seconds or 0) / 3600
    return round(-size if degrees.startswith("-") else size, 4)


def _degrees(celsius: float) -> int:
    """Whole, halves up: 2.5 is 3, -2.5 is -2."""
    return math.floor(celsius + 0.5)


def _condition(code: int) -> Condition:
    if (condition := CONDITIONS.get(code)) is None:
        raise CommandError(UNAVAILABLE, f"Open-Meteo gave an unknown WMO weather code {code}")
    return condition
