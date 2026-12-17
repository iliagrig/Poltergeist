# Jobs

A command can leave a reply for later: the hub keeps it across restarts and, once it's due, says it on the node that asked. Timers are the first user ([0004](../adr/0004-commands-run-as-jobs.md)).

## Goal

```
$ uv run felix chat
> поставь таймер на 5 минут
Засекаю 5 минут.
> сколько осталось на таймере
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

When a due job is said:

```mermaid
flowchart LR
    D[due] --> C{"its node<br/>connected?"}
    C -->|yes| B{"in a turn?"}
    B -->|no| S[say it]
    B -->|yes| W[after turn_end] --> S
    C -->|no| G{"back within<br/>60 s of due?"}
    G -->|yes| B
    G -->|no| X[drop, log]
```

- The hub loads the store at start. A job that fell due while the hub was down counts as due at start, so 60 s covers a restart too.
- `felix chat` keeps its jobs in memory and prints what's due: it has no nodes.

## Timers

`plugins/skill/timers`: a timer is a job, so the plugin keeps no state of its own.

| Command | Arguments | Example | Reply kind |
|---|---|---|---|
| `timers.start` | `duration`, 1 s to 24 h | поставь таймер на 5 минут | `timer_started` |
| `timers.left` | | сколько осталось на таймере | `timers_left`, soonest first; `no_timers` |
| `timers.cancel` | `duration`, optional | отмени таймер | `timer_cancelled`, `soonest_timer_cancelled`, `no_such_timer`, `no_timers`, `which_timer` |
| A timer's end | | | `timer_elapsed` |

- A phrase sees its node's timers only.
- `cancel` without a duration cancels the node's only timer. Among several, it cancels none: `which_timer` asks for the duration.
- With a duration, `cancel` cancels the timer set for it. Of several set for it, the soonest, and says so: `soonest_timer_cancelled`. None set for it: `no_such_timer`.
- Arguments come from the phrase: [intents](intents.md#arguments). The replies' words: [dialog](dialog.md#reply-kinds).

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

The port in the sdk; the hub implements it:

```python
class Jobs(Protocol):
    """The plugin's jobs, set from the caller's node."""

    async def schedule(self, at: datetime, *, announce: Reply) -> Job: ...

    async def scheduled(self) -> list[Job]: ...  # soonest first

    async def cancel(self, job: Job) -> bool: ...  # False if it's said or gone


class Job(BaseModel, frozen=True):
    id: str
    at: AwareDatetime
    announce: JsonValue  # the reply, as JSON
```

The store is a port in the hub's application layer: a JSON file for `felix hub`, memory for `felix chat` and tests.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| What a due job does | Says a reply · runs a command · the plugin runs its own asyncio timers | Says a reply: all that timers need. Running a command comes with alarms and automations; store and scheduler stay. A plugin's own timers die with the hub |
| Where jobs are kept | Memory · `jobs.json` in the state directory · SQLite | `jobs.json`, written whole like [`nodes.json`](node.md#joining): a few dozen jobs. SQLite once something needs queries |
| A job whose node is away | Drop · wait for it · say it elsewhere | Wait 60 s from due, then drop and log: covers a restart and a reconnect. A timer said much later only confuses. Other nodes and the phone come with notifiers |
| During a turn | Interrupt it · after `turn_end` | After `turn_end`: one turn at a time stays the node's rule |
| How it sounds | Words · a chime, then words · ringing until «стоп» | Words, once. Ringing needs «стоп» heard while the speaker plays |
| Whose timers a phrase sees | Its node's · the home's | Its node's: «сколько осталось» in the kitchen means the kitchen's timer, as on other smart speakers |
| Cancel among several | All · the soonest · none | None, and `which_timer` asks for the duration: cancelling the wrong timer is worse than a second phrase |
| Cancel a duration no timer has | The only timer · none | None, and `no_such_timer` says so: the same reason |
| Cancel a duration several timers have | Ask · all · the soonest | The soonest, and the reply says so: asking again can't tell them apart |
| Timer replies | Reply kinds · the LLM words them | Kinds: instant and offline. They belong to timers, not to this plugin: a Home Assistant timer plugin returns the same |
| Longest timer | None · 24 h | 24 h: anything longer is an alarm or a reminder |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | `en` and `ru`: durations parsed and said in both. A job is said in its turn's language |
| Time: zones, daylight saving | Due times are UTC instants, so the zone and DST don't move a timer. A system clock that jumps does |
| Errors: what the user hears, what the logs get | No duration in the phrase: «Не понимаю.» Over 24 h: «Не получилось.» A dropped job: one log line with its node and reply. An unreadable `jobs.json`: the hub doesn't start and names the file |
| Offline: what works without internet | All of it; speaking the end needs TTS, as every answer does |
| Users: who asked, what they may do | Jobs carry the actor. Per-user timers come with users |
| Security: untrusted input, secrets | Phrases are parsed, never evaluated; durations capped at 24 h. `jobs.json` is private to the hub's user, like the other state files |
| Latency: how long, against which budget | Scheduling writes one small file, well under the 1 s budget. A due job sounds as soon as TTS's first audio arrives, as an answer does |
| Config: what is configurable | Nothing |
| Tests: how we check it, evals included | Jobs on a fake clock and store; announcements on a fake node; a restart with a job due. End to end: a 1 s timer in chat. [Intents evals](intents.md#arguments) check each phrase's duration |
| Plugin authors: what they have to write | `ctx.jobs.schedule(at, announce=reply)`; arguments typed `timedelta` come from the phrase |

## Out of scope

- Alarms and reminders; ringing until «стоп», which needs listening while the speaker plays.
- Labels («таймер для пасты»), pausing, adding time («добавь минуту»).
- Saying a job on another node or the phone: with notifiers.
- The job states, deadlines and events of [0004](../adr/0004-commands-run-as-jobs.md): with long jobs, such as the agent's background work.
