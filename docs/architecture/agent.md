# Agent

When the fast path isn't sure, an LLM answers: in words, or by running commands and saying what came of them ([0006](../adr/0006-agent-loop-over-commands.md), [0012](../adr/0012-intents-by-meaning-agent-fallback.md)).

## Goal

```
$ uv run felix chat
> который час
Сейчас 14:05.                  # the fast path: no LLM
> а который час в Токио
В Токио сейчас 22:05.          # the agent: the home's time is in its prompt
> кто написал «Войну и мир»
Лев Толстой.
> поставь таймер на час
Таймеры я пока не умею.
```

By voice, the hub logs when the first sentence was ready:

```
mac > а который час в Токио
mac < В Токио сейчас 22:05.
mac: turn 4: text in 0.31 s, first sentence in 0.80 s, first audio in 1.02 s
```

## Flow

`Assistant.answer` calls the agent where it says "not understood" today:

```mermaid
sequenceDiagram
    participant I as Chat or voice
    participant A as Assistant
    participant M as Intents
    participant G as Agent
    participant L as LLM
    participant C as Commands
    I->>A: turn: text, actor, language STT heard
    A->>M: text
    M-->>A: none
    A->>G: text, language, actor
    G->>L: prompt, tools
    L-->>G: call lights-off
    G->>C: invoke lights.off
    C-->>G: succeeded
    G->>L: the result
    L-->>G: text, as it's written
    G-->>A: text, as it's written
    A-->>I: answer: language, text as it's written
```

The loop:

```mermaid
flowchart LR
    P[phrase] --> S["LLM step"]
    S --> T{"calls tools?"}
    T -->|yes| C["run the commands<br/>in parallel"] --> S
    T -->|no| D[answer]
    S -.->|"a limit"| X["cancel: the text so far,<br/>or the failed message"]
```

Where the parts live:

```mermaid
flowchart LR
    A[Assistant] --> G["Agent<br/>hub application"]
    G --> C[Commands]
    G --> L["LanguageModel<br/>port in sdk"]
    P["plugins/llm/*"] -. implements .-> L
```

By voice, Felix speaks the first sentence while the LLM writes the rest ([0005](../adr/0005-streaming-voice-pipeline.md)):

```mermaid
sequenceDiagram
    participant G as Agent
    participant V as Voice turn
    participant T as Text to speech
    participant N as Node
    G-->>V: "В Токио сейчас"
    G-->>V: " 22:05. Там"
    Note over V: a sentence ends
    V->>T: В Токио сейчас 22:05.
    T-->>V: audio
    V-->>N: audio
    G-->>V: " уже вечер."
    Note over V: the text ends
    V->>T: Там уже вечер.
```

- A sentence ends at `.`, `!`, `?` or `…` followed by a space, or at a line break; the text's end ends the last one.
- Sentences synthesize in order, one request each, as ElevenLabs takes a text per call ([voice](voice.md#decisions)).
- A fast-path answer is one piece, so it speaks as today.

## Prompt

| Part | Holds | Changes |
|---|---|---|
| System | Who Felix is. Speech, not text: one or two short sentences, no markdown, lists or links. Act only through tools; say so when none fits, never pretend. Never ask back: the node doesn't listen after a reply | Never |
| Tools | Every command: `clock-now`, its docstring, its arguments' JSON Schema | When plugins change |
| Message | The phrase, the language to answer in, the home's time and zone: `Thursday 2026-12-17 14:05, Europe/Vienna` | Every turn |

- The system prompt is the hub's, in English. The reply language is a fact in the message, so the prompt stays one.
- Unchanging parts come first, so providers cache them.
- The agent words the whole reply itself, reply kinds included: it combines several results and the user's own words.

## Limits

| Limit | Value | Why |
|---|---|---|
| LLM steps per turn | 4 | Two rounds of tools and an answer; more means a loop |
| Time per turn | 10 s | Longer is silence on a speaker; long work is a background job, later |
| Output per step | 300 tokens | A spoken reply needs ~60; the rest is room for tool calls |

A limit cancels the run. The user hears the text written so far, or the `failed` message if there is none.

## LLM provider

Published numbers, from Artificial Analysis on 2026-12-17, don't decide it: they average prompts of 1k to 100k tokens, are timed from the US, and have no thinking-off figures for Claude. So [evals](#evals) time the shortlist from the Hetzner VPS on our own prompt, before this design is approved.

| Model | Per 1M tokens, in / out | First answer token, published | EU hosting | Trains on API data | On the list for |
|---|---|---|---|---|---|
| Claude Haiku 5.5, thinking off | $0.10 / $0.50 | 8.1 s with thinking at low; off: not measured | No: global or US | No | Tool use; caches prompts from 512 tokens |
| OpenAI gpt-6-luna, no reasoning | $0.10 / $0.50 | 1.65 s | Through sales, +10% | No | Price; tool use |
| Cerebras gpt-oss-120b, low reasoning | $0.35 / $0.75, unofficial | 0.57 s | No | Keeps no prompts | The fastest published |
| Mistral Small 4 | $0.15 / $0.60 | 1.54 s | Yes, by default | Opt-out | EU hosting |

Out:

| Option | Why not |
|---|---|
| Gemini 3.5 Flash-Lite | Thinking can't be turned off: 4.4 s |
| Groq gpt-oss-120b | Cerebras' model, slower, no parallel tool calls |
| The larger model of each | 2–20 s to the first answer token |
| A local model on the VPS | Its 4 cores read a 1,500-token prompt in ~35 s. Belongs on a home hub with a GPU |
| OpenAI realtime, speech to speech | One vendor for the whole turn ([0005](../adr/0005-streaming-voice-pipeline.md)); $10 / $20 for audio |

Russian quality isn't published for any of them: `evals/agent` in `ru` measures it. The pick, in order:

1. No wrong command in `en` or `ru`.
2. The fastest first sentence from the VPS: median, then the worst.
3. Price, then EU hosting.

An agent turn takes the fast path's ~1.0 s ([voice](voice.md#latency)) plus the LLM's time to its first sentence: one step for an answer in words, two with a command. At 0.5 s a step that's 1.5 and 2 s; [0004](../adr/0004-commands-run-as-jobs.md) lets voice hold about 1.5 s.

## API

The port in the sdk: one step, streamed. The hub runs the loop.

```python
@dataclass(frozen=True)
class Tool:
    name: str  # letters, digits, _ and -: clock-now
    description: str
    parameters: JsonSchema


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: JsonValue


@dataclass(frozen=True)
class ToolResult:
    call: str  # ToolCall.id
    content: JsonValue
    failed: bool = False


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str = ""
    calls: Sequence[ToolCall] = ()  # the assistant's
    results: Sequence[ToolResult] = ()  # the user's, answering them


@runtime_checkable
class LanguageModel(Protocol):
    def respond(
        self, system: str, messages: Sequence[Message], tools: Sequence[Tool]
    ) -> AsyncIterator[str | ToolCall]:
        """One step: text as it's written, then the tools it calls.

        `system` and `tools` stay the same from turn to turn: a provider may cache them.
        """
        ...
```

A provider plugin, as for any port; Anthropic's, if Claude wins:

```python
class AnthropicConfig(BaseModel):
    api_key: SecretStr = secret("ANTHROPIC_API_KEY")
    model: str = "claude-haiku-5-5"


plugin = Plugin("anthropic", config=AnthropicConfig)


@plugin.provider
def language_model(config: AnthropicConfig) -> LanguageModel:
    return Claude(config)
```

The answer becomes a stream; a pack's message is one piece:

```python
@dataclass(frozen=True)
class Answer:
    language: str
    text: AsyncIterator[str]
```

The agent's events, for chat, voice and later the admin panel, as 0006 says:

```python
type AgentEvent = TextDelta | ToolStarted | ToolFinished | Done
```

Skills don't change. The docstring is what the LLM reads to choose a command, so it says what the command does:

```python
@plugin.command(examples=["what time is it"])
async def now() -> CurrentTime:
    """Tell the current time."""
```

```toml
# hub.toml
[providers]
language_model = ["anthropic"]   # only when several are installed

[plugins.anthropic]
model = "claude-haiku-5-5"
```

Without its key, the plugin is off with a warning, and a phrase the fast path misses gets "Не понимаю." as today.

## Evals

`evals/agent` runs the agent on ~10 typical commands, faked as in [intents](intents.md#embedding-provider): lights, timers, weather, music.

```toml
# evals/agent/ru.toml: phrase → the commands it must run; [] answers in words only
"выключи свет на кухне" = [{ "lights.off" = { room = "kitchen" } }]
"который час в Токио" = []
"поставь таймер на час" = [{ "timers.start" = { duration = "PT1H" } }]
"кто написал «Войну и мир»" = []
```

```
$ uv run poe evals-agent        # every provider whose key is set; cents
agent anthropic ru: 30 phrases, right 29, wrong 0, missed 1, language 30 of 30, speakable 30, first sentence 0.62 s median, at most 1.10
```

| Measure | Fails when |
|---|---|
| Commands: the right ones with the right arguments | Any wrong command runs: a wrong action is worse than none |
| Language: the reply's, by the language detector | Any is wrong |
| Speakable: no markdown, at most two sentences | Any isn't |
| First sentence: from the request to the first sentence | Never: the network varies |

- Every installed provider whose key is set runs, as in `evals/stt`.
- On demand, like `evals/stt`: it needs keys and costs cents.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| Where the loop runs | The hub · the provider · a framework | The hub, as 0006 says: limits, events and cancellation work alike for every provider |
| Port shape | Our own messages and stream · OpenAI's chat format · each vendor's types | Our own, small: a vendor maps to it in one plugin and keeps caching and thinking settings to itself. OpenAI's format is a vendor's, and its fields drift |
| Tool names | `clock.now` · `clock-now` | `clock-now`: vendors allow only letters, digits, `_` and `-`. Command names have no `-`, so the mapping is reversible |
| Which commands are tools | Every one · those the actor may run · the nearest by meaning | Every one: a handful now. The actor's, with permissions; the nearest, past ~30 commands |
| Who words the reply | The LLM · packs, for kinds | The LLM: it joins results and the user's words. Packs stay the fast path's |
| The time | In the message · only through `clock.now` | In the message: "what's the date" and "in Tokyo" need no step. Its cost: learning from such phrases waits |
| Follow-ups | History per node · each turn alone | Each turn alone: the node doesn't listen after a reply, so "а в Лондоне?" needs the wake word and a conversation anyway |
| Answer | Text · a stream of text | A stream: chat prints as the LLM writes, voice speaks the first sentence early. The fast path yields one piece |
| Sentence splitter | pysbd · our own rule | Our own: it cuts a stream as it arrives; pysbd takes whole texts. The prompt asks for plain sentences, so abbreviations are rare |
| Limits | Configured · constants | Constants, until someone needs another value |
| Thinking | On · off | Off: it comes before the first word. The provider's setting; evals show whether tool choice holds without it |
| First plugin | The winner's own SDK · one plugin for OpenAI-compatible APIs | Depends on the winner. gpt-6-luna, Cerebras and Mistral all take the OpenAI format: one plugin with a `base_url` serves them and, later, a local llama.cpp server. Claude gets its own: the compatible endpoint drops caching and thinking settings |
| No LLM | An error · as today | As today: misses get `not_understood`; a missing key warns, as for any plugin |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | The reply is in the turn's language, any with a pack; the prompt is English. Evals in `en` and `ru` |
| Time: zones, daylight saving | Each message carries the home's local time, weekday and zone, looked up at the turn, so DST is right |
| Errors: what the user hears, what the logs get | The provider fails or a limit hits: the text so far or `failed`; the log names it, `mac: agent failed: …`. A failed command reaches the LLM as its code, and the LLM says it in words |
| Offline: what works without internet | The fast path, as today. A local model later, on a home hub with a GPU |
| Users: who asked, what they may do | Commands run as the turn's actor, as on the fast path. Every command is a tool until permissions |
| Security: untrusted input, secrets | The phrase and tool results are untrusted: an injected phrase runs only what its speaker could ask for. Only phrases the fast path misses leave the hub: the text, its language and the time; no audio. The key comes from the environment |
| Latency: how long, against which budget | See [LLM provider](#llm-provider) |
| Config: what is configurable | `[providers] language_model`; `model` in the provider's `[plugins.<name>]`. Limits are constants |
| Tests: how we check it, evals included | The loop on a fake `LanguageModel` in `felix_sdk.testing`: tools, parallel calls, each limit, failures, cancellation. The splitter in `en` and `ru`. The plugin against a fake API server. Chat end to end on the fake. [Evals](#evals) on demand |
| Plugin authors: what they have to write | Skills: a docstring that says what the command does. An LLM provider: `respond` |

## Out of scope

- Background jobs for long work: with jobs ([0004](../adr/0004-commands-run-as-jobs.md)).
- Conversations: follow-ups, questions back, listening after a reply.
- Learning phrases as examples ([0012](../adr/0012-intents-by-meaning-agent-fallback.md)): "который час в Токио" may run `clock.now`, but must not become its example. It needs a rule for when a phrase means exactly its command.
- Wording a fast-path result without a kind: with the first plugin that returns one.
- A filler phrase while the agent works: if evals show agent turns past 1.5 s.
- Fallbacks to a second provider and a local model: with them.
- Confirming risky commands, such as unlocking a door: with permissions.
