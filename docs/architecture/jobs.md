# Jobs

A command can leave work for later: the hub keeps it across restarts and, once it's due, says a reply on the node that asked. Timers and alarms use it ([0004](../adr/0004-commands-run-as-jobs.md)).

## Goal

```
$ uv run felix chat
> поставь таймер на 5 минут
Засекаю 5 минут.
> сколько осталось
Ещё 4 минуты 52 секунды.
> set a timer for an hour and a half
Timer set for 1 hour 30 minutes.
> отмени таймер на полтора часа
Отменил таймер на 1 час 30 минут.
Таймер на 5 минут закончился.      # 5 minutes after it was set
```

By voice, the end is said on the node that set the timer:

```
kitchen > поставь таймер на 5 минут
kitchen < Засекаю 5 минут.
kitchen < Таймер на 5 минут закончился.
```

Alarms ring at the home's time:

```
> разбуди меня в 7 утра
Будильник на завтра, 7:00.
> будильник по будням на 6:30
Будильник по будням, 6:30.
> какие будильники стоят
Завтра в 6:30, по будням. Завтра в 7:00.
> отмени будильник на семь
Отменил будильник на 7:00.
Будильник, 6:30.                   # the next morning
```

An alarm whose node is off rings on the others, then says why:

```
bedroom > разбуди меня в 7
bedroom < Будильник на завтра, 7:00.
                                   # at 7:00 bedroom is off
kitchen < Будильник, 7:00.
kitchen < Извини, говорю отсюда: колонка «bedroom» выключена.
```

## Flow

```mermaid
sequenceDiagram
    participant A as Assistant
    participant T as timers
    participant J as Jobs
    participant S as Store
    participant R as Replies, TTS
    participant N as Node kitchen
    A->>T: timers.start {duration: PT5M}, from kitchen
    T->>J: in 5 minutes, announce TimerElapsed
    J->>S: save: when, actor, turn's language, reply
    T-->>A: TimerStarted
    Note over J: 5 minutes
    J->>R: TimerElapsed, ru
    R-->>J: audio of «Таймер на 5 минут закончился.»
    J->>N: announce
    J->>S: remove
```

A job can run its plugin's handler instead, and the hub says what it returns. An alarm rings that way, and a repeating one sets its next ring:

```mermaid
sequenceDiagram
    participant A as Assistant
    participant P as alarms
    participant J as Jobs
    participant N as Node bedroom
    A->>P: alarms.set {time: 06:30, days: weekdays}, from bedroom
    P->>J: Friday 06:30 at home, run ring {06:30, weekdays}
    P-->>A: AlarmSet
    Note over J: Friday 06:30
    J->>P: ring {06:30, weekdays}, as bedroom
    P->>J: Monday 06:30 at home, run ring {06:30, weekdays}
    P-->>J: AlarmRinging
    J->>N: «Будильник, 6:30.»
```

- The handler runs before its reply is said, so a repeating alarm keeps its next ring even if no node hears this one.
- The store keeps a handler's name and arguments in place of the reply.

When a due job is said:

```mermaid
flowchart LR
    D[due] --> C{"its node<br/>connected?"}
    C -->|yes| B{"in a turn?"}
    B -->|no| S[say it]
    B -->|yes| W[after turn_end] --> S
    C -->|no| E{"elsewhere, and<br/>others connected?"}
    E -->|yes| O["say it on each,<br/>then the apology"]
    E -->|no| G{"a node back within<br/>60 s of due?"}
    G -->|yes| B
    G -->|no| X[drop, log]
```

- `elsewhere` is the job's: alarms set it, timers don't. Without it, only its own node counts as back.
- The hub loads the store at start. A job that fell due while the hub was down counts as due at start, so 60 s covers a restart too.
- `felix chat` keeps its jobs in memory and prints what's due: it has no nodes.

## Timers

`plugins/skill/timers`: a timer is a job, so the plugin keeps no state of its own.

| Command | Arguments | Example | Reply kind |
|---|---|---|---|
| `timers.start` | `duration`, 1 s to 24 h | поставь таймер на 5 минут | `timer_started` |
| `timers.left` | | сколько осталось | `timers_left`, soonest first; `no_timers` |
| `timers.cancel` | `duration`, optional | отмени таймер | `timer_cancelled`, `soonest_timer_cancelled`, `no_such_timer`, `no_timers`, `which_timer` |
| A timer's end | | | `timer_elapsed` |

- A phrase sees its node's timers only.
- `cancel` without a duration cancels the node's only timer. Among several, it cancels none: `which_timer` asks for the duration.
- With a duration, `cancel` cancels the timer set for it. Of several set for it, the soonest, and says so: `soonest_timer_cancelled`. None set for it: `no_such_timer`.
- Arguments come from the phrase: [intents](intents.md#arguments). The replies' words: [dialog](dialog.md#reply-kinds).

## Alarms

`plugins/skill/alarms`: an alarm is a job whose handler rings it, so this plugin keeps no state of its own either.

| Command | Arguments | Example | Reply kind |
|---|---|---|---|
| `alarms.set` | `time`; `day` or `days`, optional | разбуди меня в 7 утра; будильник по будням на 6:30 | `alarm_set`; `alarm_in_past` |
| `alarms.list` | | какие будильники стоят | `alarms`, soonest first; `no_alarms` |
| `alarms.cancel` | `time`, optional | отмени будильник на семь | `alarm_cancelled`, `soonest_alarm_cancelled`, `no_such_alarm`, `no_alarms`, `which_alarm` |
| An alarm's ring | | | `alarm_ringing`; on another node, then `said_elsewhere` |

- `time`: «в 7 утра», «на 6:30», «в половине восьмого», «без пятнадцати семь», "at 7 am", "half past six". An hour from 1 to 12 without «утра» or «вечера» is the sooner of the two: «в 7» said at 15:00 is 19:00, at 23:00 it's 7:00 tomorrow. The reply names the day and the 24-hour time, so a wrong guess is heard.
- No `day` or `days`: the next such time, today or tomorrow. `day` up to a year ahead; today, with the time gone: `alarm_in_past`.
- `days`: «по будням», «каждый день», «по субботам», "on weekdays". Each ring sets the next in the home's time, so a DST switch doesn't move it.
- `cancel` follows timers' rules, by time instead of duration. A phrase sees its node's alarms only.
- An alarm needs the home's IANA zone, such as `Europe/Vienna`. Without one, `alarms.set` fails and the log names `hub.timezone`.

```toml
[plugins.alarms]
elsewhere = true  # its node off when due: ring on the connected ones, then apologize
```

Slices, one PR each:

| Slice | Users get | Adds |
|---|---|---|
| 0 | Weather and alarms at home without `hub.timezone` | The hub reads the system's IANA zone, as [config](config.md) promises. Today it gets a fixed offset, such as `CET` |
| 1 | «разбуди меня в 7», «будильник на завтра на 8:30», said once on its node | `time` arguments; job handlers; `alarms.set` |
| 2 | Listing and cancelling | `alarms.list`, `alarms.cancel` |
| 3 | Its node off: rings on the others, then apologizes | `elsewhere` |
| 4 | «по будням в 6:30» | `days` arguments; `ring` sets the next |

## API

A command schedules a reply through its context:

```python
class Timer(BaseModel):
    duration: timedelta = Field(ge=timedelta(seconds=1), le=timedelta(hours=24))


@plugin.command(examples=["set a timer for 5 minutes", "start a 10 minute timer"])
async def start(timer: Timer, ctx: Context) -> TimerStarted:
    """Start a timer; when it ends, Felix says so where it was set."""
    ending = TimerElapsed(duration=timer.duration)
    await ctx.jobs.schedule(datetime.now(UTC) + timer.duration, announce=ending)
    return TimerStarted(duration=timer.duration)
```

Or a handler to run once due. Neither the matcher nor the agent sees a handler:

```python
class Alarm(BaseModel):
    time: time  # «в 7 утра»
    day: date | None = None  # «завтра»
    days: frozenset[Weekday] = frozenset()  # «по будням»; none: once


@plugin.command(examples=["wake me up at 7 am", "разбуди меня в 7 утра"])
async def set(alarm: Alarm, config: AlarmsConfig, ctx: Context) -> AlarmSet | AlarmInPast:
    """Set an alarm; Felix rings it where it was set."""
    at = alarm.next_ring(datetime.now(ctx.zone))
    await ctx.jobs.schedule(at, run=ring, args=alarm, elsewhere=config.elsewhere)
    return AlarmSet(at=at, days=alarm.days)


@plugin.job
async def ring(alarm: Alarm, config: AlarmsConfig, ctx: Context) -> AlarmRinging:
    """Runs once due, as whoever set it."""
    if alarm.days:
        then = alarm.next_ring(datetime.now(ctx.zone))
        await ctx.jobs.schedule(then, run=ring, args=alarm, elsewhere=config.elsewhere)
    return AlarmRinging(time=alarm.time)
```

The port in the sdk; the hub implements it:

```python
class Jobs(Protocol):
    """The plugin's jobs, set from the caller's node."""

    async def schedule(
        self,
        at: datetime,
        *,
        announce: Reply | None = None,  # a reply to say, or
        run: JobHandler | None = None,  # a handler whose reply is said
        args: BaseModel | None = None,  # the handler's
        elsewhere: bool = False,  # its node away: say it on the connected ones
    ) -> Job: ...

    async def scheduled(self) -> list[Job]: ...  # soonest first

    async def cancel(self, job: Job) -> bool: ...  # False if it's said or gone


class Job(BaseModel, frozen=True):
    id: str
    at: AwareDatetime
    announce: JsonValue  # the reply, as JSON; None for a handler's job
    args: JsonValue  # the handler's arguments, as JSON; None for a reply's
```

The store is a port in the hub's application layer: a JSON file for `felix hub`, memory for `felix chat` and tests.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| What a due job does | Says a reply · runs its plugin's handler · runs a command · the plugin runs its own asyncio timers | A reply, or a handler whose reply is said. A timer's end is known when it's set; an alarm sets its next ring when it rings. A command would let the matcher and the agent ring an alarm. A plugin's own timers die with the hub |
| A job scheduler: own or a service | Ours in the hub · Inngest · Trigger.dev | Ours: a few dozen jobs, each "at X, say or run Y". A service is one more process to keep up for the one feature that mustn't fail, offline on a Pi too. Trigger.dev needs Postgres, Redis and ClickHouse; Inngest's server is SSPL. Their strength, many-step flows across workers, we don't need |
| Repeats | The hub repeats a rule · the handler sets the next | The handler: the hub stays "at X, run Y"; weekdays and DST are the plugin's rule |
| Where jobs are kept | Memory · `jobs.json` in the state directory · SQLite | `jobs.json`, written whole like [`nodes.json`](node.md#joining): a few dozen jobs. SQLite once something needs queries |
| A job whose node is away | Drop · wait for it · say it elsewhere | Wait 60 s from due, then drop and log: covers a restart and a reconnect. A timer said much later only confuses. An alarm, unless `elsewhere = false`, rings at once on the other connected nodes and apologizes: a missed alarm costs more than a wrong room. The user's choice |
| Which other nodes | All connected · one set in config · the one used last | All connected: whoever set the alarm may be in any room |
| How the apology names the node | By its name · without a name | By its name after «колонка»: «колонка «bedroom» выключена» needs no case ending |
| During a turn | Interrupt it · after `turn_end` | After `turn_end`: one turn at a time stays the node's rule |
| How it sounds | Words · a chime, then words · ringing until «стоп» | Words, once. Ringing needs «стоп» heard while the speaker plays |
| Whose timers a phrase sees | Its node's · the home's | Its node's: «сколько осталось» in the kitchen means the kitchen's timer, as on other smart speakers |
| Cancel among several | All · the soonest · none | None, and `which_timer` asks for the duration: cancelling the wrong timer is worse than a second phrase |
| Cancel a duration no timer has | The only timer · none | None, and `no_such_timer` says so: the same reason |
| Cancel a duration several timers have | Ask · all · the soonest | The soonest, and the reply says so: asking again can't tell them apart |
| Timer replies | Reply kinds · the LLM words them | Kinds: instant and offline. They belong to timers, not to this plugin: a Home Assistant timer plugin returns the same |
| Longest timer | None · 24 h | 24 h: anything longer is an alarm or a reminder |
| «в 7», with no «утра» or «вечера» | Always 7:00 · the sooner of 7:00 and 19:00 · ask | The sooner, as Google does; the reply names the day and the 24-hour time. Asking needs the node to listen after a reply |
| Whose alarms a phrase sees | Its node's · the home's | Its node's, as timers: an alarm is the bedroom's. Per-user alarms come with users |
| Reading times | dateparser · our parser on the language's word lists, as durations | Ours: dateparser read 2 of 10 Russian alarm phrases, missing «в 7 утра», «в половине восьмого», «без пятнадцати семь» |
| No IANA zone | A fixed offset · refuse | Refuse: a fixed offset rings an hour off after a DST switch |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | `en` and `ru`: durations, times and weekdays parsed and said in both. A job is said in its turn's language |
| Time: zones, daylight saving | Due times are UTC instants, so the zone and DST don't move a timer. An alarm's time is the home's: each ring's instant comes from the home's IANA zone, so 7:00 stays 7:00 across a DST switch. A time the switch skips, 02:30 in March, rings at 03:30. A system clock that jumps moves both |
| Errors: what the user hears, what the logs get | No duration or time in the phrase: «Не понимаю.» Over 24 h, or a day over a year ahead: «Не получилось.» No IANA zone: «Не получилось.», and the log names `hub.timezone`. A dropped job: one log line with its node and reply. A handler that raises: a log line, nothing said; a repeating alarm stops, and the line says so. An unreadable `jobs.json`: the hub doesn't start and names the file |
| Offline: what works without internet | All of it; speaking the end needs TTS, as every answer does |
| Users: who asked, what they may do | Jobs carry the actor. Per-user timers and alarms come with users |
| Security: untrusted input, secrets | Phrases are parsed, never evaluated; durations capped at 24 h, alarm days at a year. A handler runs only from its own plugin's jobs. `jobs.json` is private to the hub's user, like the other state files |
| Latency: how long, against which budget | Scheduling writes one small file, well under the 1 s budget. A due job sounds as soon as TTS's first audio arrives, as an answer does |
| Config: what is configurable | `[plugins.alarms] elsewhere`, on by default |
| Tests: how we check it, evals included | Jobs on a fake clock and store; announcements on a fake node; a restart with a job due. Handlers: one that reschedules, one that raises. `elsewhere` on fake nodes: its own away, others connected, none. A weekday alarm across Vienna's March and October switches. End to end: a 1 s timer in chat. [Intents evals](intents.md#arguments) check each phrase's duration, time and weekdays |
| Plugin authors: what they have to write | `ctx.jobs.schedule(at, announce=reply)`, or `run=handler, args=…` with a `@plugin.job` handler; arguments typed `timedelta` or `time` come from the phrase |

## Out of scope

- Ringing until «стоп», «отложи на 10 минут»: they need listening while the speaker plays, or between rings. Their own design, after slice 4.
- Reminders («напомни в 6 позвонить маме»): a reply in the user's own words.
- Labels («таймер для пасты», «будильник на работу»), pausing, adding time («добавь минуту»), skipping one ring («отмени завтрашний»), «разбуди через 8 часов».
- A sound or music instead of words; the weather with the alarm.
- Commands run later («выключи свет через час»): with devices, through a handler.
- Saying a job on the phone: with notifiers.
- The job states, deadlines and events of [0004](../adr/0004-commands-run-as-jobs.md): with long jobs, such as the agent's background work.
