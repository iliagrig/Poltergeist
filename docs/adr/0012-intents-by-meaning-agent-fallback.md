# 0012. Intents: match by meaning, fall back to the agent

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- People word one request many ways, in several languages: "what time is it", "сколько времени", "как поздно сейчас". No list of templates covers them.
- The LLM agent understands any wording, but costs about a second and money per request, and is slow on a CPU-only server.
- Most requests are a few frequent, simple commands.

## Decision

A cascade: a fast match by meaning, and the agent for everything it isn't sure about.

```mermaid
flowchart LR
    T[text] --> F{"fast path<br/>nearest example by meaning"}
    F -->|confident| C[command]
    F -->|not sure| A[LLM agent] --> C
    A -.->|learns the phrase| F
```

- Each command gives a few example phrases, not every variant.
- An embedding model turns text into a vector of meaning; the fast path picks the nearest example. The model is multilingual, so English examples also catch other languages. Examples in a language are added where evals show the need.
- The fast path acts only above a confidence threshold: a wrong action is worse than a slower right one. `evals/intents/` measures hits and false hits per command and language and sets the threshold.
- Arguments come from parsers picked by the command's schema: durations, numbers, device names.
- Replies are templates per language: unlike requests, they are finite.
- Phrases the agent resolves to a command are kept locally as new examples.
- The matcher is a port, and the embedding model a provider ([0008](0008-providers-with-fallbacks.md)), local or cloud.

## Consequences

- **Gain:** any wording works; frequent ones in tens of milliseconds and offline.
- **Gain:** a plugin author writes a few English examples, not a grammar per language.
- **Gain:** Polter learns how its users talk.
- **Cost:** the hub loads an embedding model of about 100M parameters.
- **Cost:** matching across languages is weaker than within one; evals show where to add examples.
- **Cost:** without an LLM, phrases the fast path misses get no answer.

## Alternatives

| Option | Why not |
|---|---|
| Phrase templates with alternatives and optional words | Still an enumeration, and a grammar per language |
| Fuzzy string matching | Catches typos, not meaning |
| The LLM for every request | About a second and money each time; slow offline on a CPU |
| A trained intent classifier | Needs training data and retraining for every new command |

## Updates

- 2026-12-13: Reply templates belong to the hub, not to plugins: [0013](0013-plugins-return-data-hub-picks-words.md).
