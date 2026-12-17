# Intents

A phrase in any language → the command it asks for, by meaning; when unsure, no command.

## Goal

```
$ uv run felix chat
> what's the time now
It's 2:05 PM.
> подскажи, который час
Сейчас 14:05.
> таймер на полтора часа
Засекаю 1 час 30 минут.
> поставь таймер
Не понимаю.
```

The clock still gives only English examples.

## Flow

At start, the hub embeds every command's examples once:

```mermaid
sequenceDiagram
    participant B as Bootstrap
    participant P as Plugins
    participant E as Embedder
    participant M as Matcher
    B->>P: load
    P-->>B: commands, one embedder provider
    B->>E: create: loads the model
    B->>M: examples of every command
    M->>E: embed examples
    E-->>M: vectors
```

A turn:

```mermaid
flowchart LR
    T[phrase] --> E[embed] --> N["nearest example<br/>of each command"]
    N --> S{"best ≥ threshold<br/>and ahead of the<br/>runner-up by margin?"}
    S -->|yes| C[the command]
    S -->|no| U["not understood<br/>the agent, later"]
```

## Arguments

A matched command reads its arguments from the phrase, through parsers picked by each argument's JSON Schema ([0012](../adr/0012-intents-by-meaning-agent-fallback.md)):

```mermaid
flowchart LR
    T["таймер на<br/>полтора часа"] --> M["matcher:<br/>timers.start"] --> P{"a parser for each<br/>argument's format"}
    P -->|"every required<br/>one found"| C["timers.start<br/>{duration: PT1H30M}"]
    P -->|"one missing"| U[not understood]
```

| Type in the args model | JSON Schema | Reads |
|---|---|---|
| `timedelta` | `"format": "duration"` | «5 минут», «двадцать одну минуту», «на полтора часа», "an hour and a half" |

- The parser reads the turn's language. Numbers in words come from number-parser; units and fractions, from the language's word list beside its pack:

```toml
# packages/hub/src/felix_hub/language/ru.toml: words Felix understands
[duration.units]
second = ["секунда", "секунду", "секунды", "секунд", "сек"]
minute = ["минута", "минуту", "минуты", "минут", "минутку", "мин"]
hour = ["час", "часа", "часов"]

[duration.fractions]
"0.5" = ["пол", "половина", "половину", "половиной"]  # «полчаса», «час с половиной»
"1.5" = ["полтора", "полторы"]
```

- Units never reach number-parser: it reads "second" as 2.

- A command whose required argument no parser reads stays unmatched, as before.
- Evals give a command with arguments a table, phrase by phrase; a wrong argument fails like a wrong command:

```toml
# evals/intents/ru.toml
["timers.start"]
"поставь таймер на 5 минут" = { duration = "PT5M" }
"таймер на полтора часа" = { duration = "PT1H30M" }
```

## Embedding provider

The model runs behind a port in the sdk; a provider plugin implements it, as [0008](../adr/0008-providers-with-fallbacks.md) requires. This is the first provider port.

Measured on 9 typical commands with 3 English examples each; 24 paraphrases and 12 near misses per language, such as "который час в Токио":

| Model | Download | Top-1 en / ru | Hits with no wrong action, en / ru | Per phrase | Memory |
|---|---|---|---|---|---|
| paraphrase-multilingual-MiniLM-L12-v2 | 224 MB | 24 / 21 | 17 / 17 | 1.4 ms | 0.7 GB |
| paraphrase-multilingual-mpnet-base-v2 | 1.1 GB | 24 / 24 | 20 / 22 | 4.2 ms | 1.5 GB |
| **the same, int8** | **266 MB** | **24 / 23** | **20 / 22** | **1.8 ms** | **0.8 GB** |
| Qwen3-Embedding-0.6B, int8 | 1.1 GB | 22 / 22 | 12 / 7 | 124 ms | |
| potion-multilingual-128M, static | 512 MB | 21 / 14 | 9 / 4 | < 0.1 ms | |

Out of 24, on an Apple M-series CPU through ONNX Runtime.

With the clock as the only command, nothing competes with it, so the threshold alone keeps near misses out:

| Clock examples | Closest near miss | Threshold with no wrong action | Paraphrases that pass |
|---|---|---|---|
| English | "which date is it", 0.76 | 0.77 | 8 of 12 |
| English and Russian | "таймер на час", 0.88 | 0.89 | 4 of 12 |

Examples in the user's language also pull in phrases that only share words with them. So evals, not intuition, decide when a language gets its own examples.

## API

A provider plugin:

```python
from felix_sdk import Embedder, Plugin

plugin = Plugin("fastembed")


@plugin.provider
def embedder() -> Embedder:
    return FastEmbedder()
```

The port in the sdk:

```python
class Embedder(Protocol):
    """Phrases to vectors: close meanings, close vectors."""

    @property
    def threshold(self) -> float: ...  # the nearest example is at least this similar

    @property
    def margin(self) -> float: ...  # and this far ahead of the runner-up command

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...
```

Skills don't change: `examples` stay plain phrases, in any language.

Evals, one file per language:

```toml
# evals/intents/ru.toml: phrases by the command they must run; none: no command
"clock.now" = ["подскажи, который час", "сколько сейчас времени"]
none = ["который час в Токио", "таймер на час", "какое сегодня число"]
```

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| Model | The table above | paraphrase-multilingual-mpnet-base-v2, int8: the best on both languages at MiniLM's cost. Apache-2.0, revision pinned |
| Runtime | sentence-transformers on PyTorch · fastembed on ONNX Runtime · our own ONNX code | fastembed (Apache-2.0): no PyTorch, any model by name for evals, maintained by Qdrant |
| Where it runs | A hub adapter · a provider plugin | Plugin `plugins/embedding/fastembed`: [0008](../adr/0008-providers-with-fallbacks.md) and [0012](../adr/0012-intents-by-meaning-agent-fallback.md) call the model a provider |
| How a plugin offers a provider | `@plugin.provides(EMBEDDER)` with a port token · a decorator per port · the factory's return annotation names the port | Return annotation, as commands pick parameters by type. mypy rejects a Protocol passed as `type[P]` |
| Matching | Nearest example · centroid per command · trained classifier | Nearest example of each command: a new example works at once, no training |
| Threshold and margin | Global · per model · per command | Per model, declared by its provider and set by evals; `[plugins.fastembed]` in the [config](config.md) overrides them |
| Example languages | English only · any language · a map per language | Any language in one list. English first; another language only if its evals improve |
| Several embedders installed | The first · config picks · error | `[providers] embedder` in the [config](config.md) picks; without it, an error naming them |
| None installed | Fall back to exact matching · error | An error naming the plugin to install: a second matcher would be kept only for this |
| Vector math | Pure Python · numpy | numpy in the hub (BSD-3-Clause): 500 examples × 768 numbers per phrase |
| Arguments | The LLM · a regex per command · parsers by JSON Schema | Parsers by schema, as [0012](../adr/0012-intents-by-meaning-agent-fallback.md) says: a plugin writes a type, not a grammar; instant and offline |
| A required argument missing | The runner-up command · not understood | Not understood: the phrase asked for this command, so another would be a wrong action. The agent tries, later |
| Numbers in words | Our own tables · number-parser · text2num | number-parser (BSD-3-Clause): Russian and English, «двадцать одну» included, pure Python. No release since 2023, so it stays behind the parser. text2num has no Russian |
| Duration words | In code · a word list per language beside its pack | Beside the pack: a new language brings what Felix says and what it understands in one folder |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | Any of the model's ~50 languages on the way in; arguments in those with a word list, `en` and `ru`. Evals in both |
| Time: zones, daylight saving | Doesn't apply |
| Errors: what the user hears, what the logs get | Unsure: "I don't understand." No embedder, or the first download fails: the hub doesn't start and says why |
| Offline: what works without internet | Everything after the model's first download |
| Users: who asked, what they may do | Doesn't apply: the same for every user |
| Security: untrusted input, secrets | ONNX files are data, not code, unlike pickled PyTorch weights. Downloaded over HTTPS at a pinned revision. Phrases stay on the hub |
| Latency: how long, against which budget | About 2 ms per phrase of the 1 s budget, on a worker thread so the event loop keeps serving. Examples embed at start: 500 in 0.5 s |
| Config: what is configurable | The provider, in `[providers] embedder`; threshold and margin, in `[plugins.fastembed]`. Models cache in `$XDG_CACHE_HOME/felix`, by default `~/.cache/felix` |
| Tests: how we check it, evals included | The matcher on a fake embedder. Evals with the real model in `poe check`: any wrong command or argument fails, hits are reported. Each parser on tables of phrases in `en` and `ru`. End to end in `en` and `ru`. CI caches the model |
| Plugin authors: what they have to write | Skills: a few English examples, as today; an argument typed `timedelta` is read from the phrase. Providers: one factory with the port as return annotation |

## Out of scope

- Detecting a turn's language: the next branch. lingua picked it right in 72 of 72 phrases, in 0.2 ms.
- Parsers beyond durations, such as numbers, dates, places and devices: with the skills that need them.
- The agent: wording results without a kind, unsure phrases, learning new examples.
- Provider fallbacks, health checks, decorators: with the second provider.
- Catching requests for capabilities nobody provides, beyond the threshold: if evals show the need.
