# 0003. Ports and adapters

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- The same logic runs on different backends: cloud or local STT, real devices or fakes, SQLite or something else.
- It also runs in different hosts: the hub process, the CLI, tests, and later a node working offline.

## Decision

Each app package is layered, and dependencies point inward. Adapters implement ports that the inner layers declare.

```mermaid
flowchart LR
    B[bootstrap] --> A[adapters] --> P[application] --> D[domain]
    A -. implements ports of .-> P
```

| Layer | Holds | Never holds |
|---|---|---|
| domain | Models and rules | I/O, frameworks |
| application | Use cases: dialog, agent loop, job runner; ports as `Protocol`s | Concrete backends |
| adapters | WebSocket, SQLite, HTTP, provider clients | Business rules |
| bootstrap | Composition root: config → plugins → object graph | Logic |

- Ports that plugins implement, like STT or storage, live in `poltergeist-sdk`. Ports only one app uses live in its `application` layer.
- import-linter enforces the layers, see [Enforcement](../architecture/repository.md#enforcement).

## Consequences

- **Gain:** use cases are tested against fakes, fast and offline.
- **Gain:** a backend is swapped through config.
- **Gain:** the dialog core is a library that another host can embed.
- **Cost:** more interfaces and files than a script would need.

## Alternatives

| Option | Why not |
|---|---|
| A web framework at the center | The framework leaks into the logic; tests need a server |
| Layers without ports | Logic calls SQLite and HTTP directly; nothing can be faked or swapped |
