# 0013. Plugins return data; the hub picks the words

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Polter should answer in whatever language the user speaks.
- If plugins write replies, every plugin needs every language, and each plugin sounds different.
- In the walking skeleton, plugins shipped reply templates per language.

## Decision

A plugin decides *what* to say; the hub decides *how*, in the turn's language.

```mermaid
flowchart LR
    P[Plugin] -->|"CurrentTime(time)"| H{Hub}
    H -->|en pack| E["It's 2:05 PM."]
    H -->|ru pack| R["Сейчас 14:05."]
```

- A plugin returns a reply kind: a typed result from a shared vocabulary in `poltergeist-protocol`.
- Every kind has a message in every language pack. Packs are Fluent files in the hub, and the languages Polter speaks are the packs that exist.
- Results outside the vocabulary are worded by the LLM from the data and its descriptions.
- Plugin error messages go to the log; the user hears the pack's.

How it works: [dialog](../architecture/dialog.md).

## Consequences

- **Gain:** a new language is one pack, and every plugin speaks it.
- **Gain:** Polter sounds the same whichever plugin answers.
- **Gain:** plugin authors write no words.
- **Cost:** the vocabulary is a shared API; a new kind needs a message in every pack.
- **Cost:** results without a kind need the LLM; offline they get "Done."

## Alternatives

| Option | Why not |
|---|---|
| Plugin templates per language | Every plugin times every language; each plugin sounds different |
| Plugins write English, the hub translates | Plugins still write words, and translating at runtime needs a model |
| The LLM words every reply | Latency and cost on every turn, and it may misstate a number |
