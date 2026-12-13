# 0008. Providers with fallbacks

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- STT, TTS, the LLM and wake word each have cloud and local options. They trade quality, cost, privacy and offline use.
- Cloud services fail, and some users want no cloud at all.

## Decision

Each capability is a port in `poltergeist-sdk`, and each implementation is a provider plugin. Config lists providers in order of preference:

```yaml
stt: [openai, faster-whisper]
llm: [anthropic, ollama]
tts: [piper]
```

- The first healthy provider serves. On an error or timeout the next one takes over.
- Decorators add timeouts, retries, a circuit breaker and metrics to any provider without changing it.
- A provider declares its features: streaming, languages, voices. The chain skips providers that lack one the turn needs.
- Offline mode is a hub at home whose chains end in local providers.

## Consequences

- **Gain:** going offline or switching vendors is a config change.
- **Gain:** a cloud outage degrades Polter instead of silencing it.
- **Cost:** a fallback mid-stream restarts that stage of the turn.
- **Cost:** answers differ between providers, so evals run per provider.

## Alternatives

| Option | Why not |
|---|---|
| One provider per capability | A cloud outage silences Polter |
| An LLM gateway such as LiteLLM | Covers only LLMs; a provider can still use one inside |
