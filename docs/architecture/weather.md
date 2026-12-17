# Weather

The weather now or on a day, at home or in a city, from [Open-Meteo](https://open-meteo.com).

## Goal

```
$ uv run felix chat
> какая погода
Сейчас 3 °C, пасмурно, вероятность осадков 80%.
> будет ли дождь завтра
Завтра от 2 до 7 °C, дождь, вероятность осадков 60%.
> какая погода в Токио
Токио: сейчас 12 °C, ясно, вероятность осадков 0%.
> what's the weather in London on Friday
London, Friday, December 18: 4 to 9°C, rain, 70% chance of precipitation.
> какая погода девятого мая
На 9 мая прогноза нет.
```

## Flow

```mermaid
sequenceDiagram
    participant H as Hub
    participant W as weather.forecast
    participant O as Open-Meteo
    H->>W: day?, zone?
    W->>W: coordinates: the zone's city, else home
    W->>O: GET forecast: now, yesterday and 16 days, in the place's zone
    O-->>W: temperature, WMO code, daily low, high, precipitation chance
    W-->>H: weather_now, weather_on or no_forecast
```

- One command, `weather.forecast`: a day reads with `date`, a place with `ZoneInfo`, both from [intents](intents.md#arguments). Without a day, the weather now; with one, that day's.
- A place's coordinates are its zone city's, from tzdata's `zone1970.tab` and `zone.tab`: «в Японии» gets Tokyo's weather.
- Home is the city of `hub.timezone`, unless `[plugins.weather]` gives coordinates.
- The plugin rounds to whole degrees and maps WMO codes to 8 conditions; the hub says them: [dialog](dialog.md#reply-kinds).
- Days are the place's own: «завтра» is the home's tomorrow, looked up in Tokyo's calendar. Yesterday comes too, as the home's today may be yesterday there.
- Without a day means no date in the phrase: «сегодня» is a day, «сейчас» isn't.

## API

```toml
[plugins.weather]
latitude = 48.21   # home, if not the city of hub.timezone
longitude = 16.37
url = "https://api.open-meteo.com/v1/forecast"   # your own Open-Meteo
```

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| Source | Open-Meteo · MET Norway · OpenWeather | Open-Meteo: no key, global, now and 16 days in one call of 0.25 s. Its free API is for non-commercial use: a commercial Felix needs a self-hosted Open-Meteo at `url`, or its paid plan, whose key the plugin will read when one is bought. MET Norway is free for business too, but wants a contact in every User-Agent and its terms accepted by a person. OpenWeather needs a key |
| Places | `ZoneInfo`, coordinates from tzdata · a place type from GeoNames | `ZoneInfo`: the clock's parser and no new data, as tzdata has the coordinates of 407 of its 411 zones. GeoNames adds «Пекин» and «Сочи» for 30,000 cities and an index |
| Home | The city of `hub.timezone` · `[plugins.weather]` coordinates · `hub.location` with `ctx.location` | The zone's city, coordinates to be exact: no setting for most homes. One plugin needs a location, so no sdk API yet |
| Now and a day | Two commands · one, now by default | One, as with `clock.date`: «какая погода» and «какая погода завтра» sound alike |
| «будет ли дождь» | A command of its own · the chance in every reply | In every reply: today's chance answers it, and no command competes with the forecast |
| Units | °C · °C or °F by setting | °C: °F waits for a home that asks |
| Who rounds | The plugin · the hub | The plugin, as the calculator: whole degrees and percent |
| Where the call lives | A weather port with providers · the skill calls Open-Meteo | The skill: one source. A port when a second arrives, as [0008](../adr/0008-providers-with-fallbacks.md) says |
| HTTP | httpx · aiohttp | httpx (BSD-3-Clause): the voice plugins use it |
| Credit, as CC BY 4.0 asks | Spoken · in the docs | The README and this doc: weather data by [Open-Meteo.com](https://open-meteo.com) |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | Phrases in any language the matcher knows; days and places as their parsers read them. Conditions and replies in each pack |
| Time: zones, daylight saving | A day is the home's, as `clock.date`'s; Open-Meteo returns the place's days, asked in its zone |
| Errors: what the user hears, what the logs get | No answer in 5 s or an error status: the pack's `failed`, and the status in the log. A dropped connect is tried again, up to 3 in the 5 s: from home, Open-Meteo dropped one in three. A day past or beyond the forecast, 15 days ahead as the last lacks the chance of precipitation: `no_forecast`. No home coordinates, as with a system zone of UTC: `failed`, and the log names the settings |
| Offline: what works without internet | Nothing of the weather; the rest of Felix works |
| Users: who asked, what they may do | Doesn't apply: the same for every user |
| Security: untrusted input, secrets | A request carries only coordinates. Responses are checked by a pydantic model |
| Latency: how long, against which budget | 0.25 s for the call, measured from Vienna, of the 1 s budget |
| Config: what is configurable | `latitude`, `longitude`, `url` |
| Tests: how we check it, evals included | The plugin on a fake transport with a recorded response: now, a day, the edges, the errors. Pack wording in `en` and `ru`. Intent evals. No end-to-end test: it would call the internet |
| Plugin authors: what they have to write | Doesn't apply |

## Out of scope

- Parts of a day, «вечером»; wind, humidity, "feels like"; weather alerts; sunrise and sunset.
- °F; past weather; caching; a paid plan's key.
- Cities without a zone: «Пекин», «Сочи».
