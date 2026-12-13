# Dialog

One turn: a phrase comes in, a reply in the same language goes out. Plugins return data; the hub picks the words.

## Goal

```
$ uv run polter chat --language ru
> what time is it
Сейчас 14:05.
> make me a sandwich
Не понимаю.

$ uv run polter chat
> what time is it
It's 2:05 PM.
```

Russian phrases on the way in arrive with matching by meaning, in a separate design.

## Flow

```mermaid
sequenceDiagram
    participant I as Chat or voice
    participant A as Assistant
    participant M as Intents
    participant C as Commands
    participant P as Plugin
    participant R as Replies
    I->>A: turn: text, language, actor
    A->>M: text
    M-->>A: clock.now
    A->>C: invoke clock.now
    C->>P: now()
    P-->>C: CurrentTime(time)
    C-->>A: succeeded, kind current_time
    A->>R: outcome, language
    R-->>A: Сейчас 14:05.
    A-->>I: reply
```

How replies pick the words:

```mermaid
flowchart LR
    S[succeeded] --> K{reply kind?}
    K -->|yes| P["the kind's message<br/>from the language pack"]
    K -->|no| L["the LLM words the data<br/>arrives with the agent"]
    L -.->|until then| D["the done message"]
    F[failed] --> E["the failed message"]
```

## Reply kinds

A reply kind is a result the hub knows how to say in every language. Kinds live in `poltergeist-protocol`, so a plugin in any language can return one.

| Kind | Fields | en | ru |
|---|---|---|---|
| `current_time` | `time`: instant with offset | It's 2:05 PM. | Сейчас 14:05. |

The hub's own messages, needed by every turn:

| Message | When | en | ru |
|---|---|---|---|
| `done` | Success with no kind to say | Done. | Готово. |
| `not_understood` | No command matched | I don't understand. | Не понимаю. |
| `failed` | Any failure | That didn't work. | Не получилось. |

- A result is either a reply kind, possibly subclassed to add fields for other callers, or the plugin's own model.
- A kind joins the vocabulary when a plugin needs it and it isn't specific to that plugin. Its PR adds its message to every pack.

## Language packs

One [Fluent](https://projectfluent.org) file per language in the hub: `packages/hub/src/poltergeist_hub/language/<code>.ftl`.

```ftl
current_time = Сейчас { DATETIME($time, timeStyle: "short") }.
done = Готово.
not_understood = Не понимаю.
failed = Не получилось.
```

- Plural rules and date, time and number formats come from each language's CLDR data.
- Instants are converted to the home time zone before formatting.
- The languages Polter speaks are the packs that exist: `en` and `ru` to start.

## Language of a turn

A turn's language comes from its input: the language STT detects in speech, or a detector for text. If the input can't tell, the configured default applies. A reply uses the pack of the turn's language, or the default's if that language has no pack.

## API

A plugin returns a kind and writes no words:

```python
from poltergeist_sdk import CurrentTime, Plugin

plugin = Plugin("clock")


@plugin.command(examples=["what time is it", "what's the time"])
async def now() -> CurrentTime:
    """Tell the current time."""
    return CurrentTime(time=datetime.now(UTC))
```

A failure carries a code for callers and a message for the log. The user hears the pack's `failed`:

```python
raise CommandError("no_alarm", "no alarm is set")
```

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| Who picks the words | Plugin templates per language, as in the skeleton · plugin writes English, the hub translates · hub vocabulary of kinds, the LLM for the rest · the LLM for every reply | Kinds plus the LLM. Plugins write no words; common replies are instant, exact and offline in every language: [0013](../adr/0013-plugins-return-data-hub-picks-words.md) |
| Message format | `str.format` · gettext · ICU MessageFormat · Fluent | Fluent: plural rules per language, CLDR formats, built for translators. `fluent.runtime` (Apache-2.0) has had no release since 2023 but works on Python 3.14; it stays behind the pack adapter so it can be replaced |
| Where kinds live | `sdk` · `protocol` | `protocol`: plugins in any language return them. `sdk` re-exports them |
| Where packs live | In the hub · a plugin per language | In the hub while languages are few and change with the vocabulary |
| Plugin error messages | Spoken · logged | Logged: they're in the developer's language |
| Language of a turn | Configured · per turn | Per turn, falling back to config. Detection comes with intents and voice |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | Any language with a pack, per turn. Plugins carry no words. `en` and `ru` to start |
| Time: zones, daylight saving | Kinds carry instants with an offset. Packs say them in the home zone, looked up at reply time so DST is right, in the locale's 12- or 24-hour format |
| Errors: what the user hears, what the logs get | The user hears the pack's `failed`. Plugin messages and crashes go to the log |
| Offline: what works without internet | Packs work offline. A result without a kind needs the LLM; offline it gets `done` |
| Users: who asked, what they may do | Unchanged: the actor travels with the command. Per-user language comes with users |
| Security: untrusted input, secrets | Plugins send data, not templates, so nothing they send is executed as a format |
| Latency: how long, against which budget | Formatting a message takes well under a millisecond |
| Config: what is configurable | Default language and home zone. Until config exists: `--language`, default `en`, and the system zone |
| Tests: how we check it, evals included | Every pack has every message; every kind renders in every language; end to end in `en` and `ru` |
| Plugin authors: what they have to write | Return a kind when one fits. No reply files |

## Out of scope

- Wording results without a kind with the LLM: with the agent.
- Detecting a turn's language: with intents and voice.
- Error kinds such as `not_found`: with timers.
- Per-user language and a 12- or 24-hour preference: with users and config.
