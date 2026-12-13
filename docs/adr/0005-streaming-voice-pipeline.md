# 0005. Streaming voice pipeline

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Users judge a voice assistant by the silence between their last word and its first.
- Step by step (record, transcribe, think, synthesize, play), a turn takes 3–5 s.
- Users interrupt, and some answers wait on a tool that takes seconds.

## Decision

Every stage consumes and produces an async stream. None waits for the previous one to finish.

```mermaid
flowchart LR
    M[mic] --> V[VAD] --> S[STT] --> T["turn<br/>fast path or agent"] --> C[sentence splitter] --> TS[TTS] --> SP[speaker]
```

| Technique | Effect |
|---|---|
| Speak the first sentence while the LLM writes the rest | The silence lasts until the first sentence, not the whole answer |
| Fast path: phrase templates run a command without the LLM | "Turn on the light" answers in about 0.3 s |
| Filler: no output for about 1 s → a short phrase or sound | The user knows Polter heard |
| Barge-in: speech during playback cancels the turn | `asyncio.TaskGroup` carries the cancellation to the LLM request and TTS |

- Budget from the end of speech to the first sound: 1 s, measured per stage in evals.
- Where each stage runs is config. Defaults: wake word and VAD on the node; STT, the turn and TTS on the hub.

## Consequences

- **Gain:** the user waits for the first sentence, not the full answer.
- **Gain:** the turn knows nothing about audio, so text chat reuses it unchanged.
- **Cost:** providers must stream, or be wrapped to stream in chunks.
- **Cost:** barge-in needs echo cancellation on nodes with a speaker.
- **Cost:** splitting text into sentences depends on the language.

## Alternatives

| Option | Why not |
|---|---|
| A batch pipeline | 3–5 s per turn |
| A speech-to-speech model only | One vendor, no local option. It can join later as a provider |

## Updates

- 2026-12-13: The fast path matches by meaning, not by templates: [0012](0012-intents-by-meaning-agent-fallback.md).
