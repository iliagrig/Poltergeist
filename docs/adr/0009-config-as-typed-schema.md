# 0009. Config as a typed schema

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- The hub, nodes and every plugin need config, and the admin panel will edit it.
- A typo should stop startup with a clear message, not break a timer at 3 a.m.
- Hand-written config docs drift from the code.

## Decision

Each plugin declares its config as a pydantic model. The kernel composes them into one schema, and everything else derives from it:

```mermaid
flowchart LR
    M[pydantic models] --> S[JSON Schema]
    S --> V[validation at startup]
    S --> F[admin panel forms]
    S --> E[editor autocompletion]
    S --> D["docs/reference/"]
```

- Invalid config stops startup and names the field: `plugins.weather.api_key: field required`.
- Secrets are referenced from the environment, never written into the file.
- The schema carries a version, and old configs are migrated on load.
- The file format is an adapter detail, chosen together with the loader.

## Consequences

- **Gain:** admin forms and reference docs come for free and never drift.
- **Gain:** mistakes surface at startup.
- **Cost:** changing a plugin's config shape takes a migration.

## Alternatives

| Option | Why not |
|---|---|
| Untyped dicts | Errors surface deep at runtime |
| Environment variables only | Don't fit nested, per-plugin config |
| Config in a database, edited only in the UI | Can't be versioned, reviewed or copied as a file |

## Updates

- 2026-12-13: A key missing from the environment turns its plugin off with a warning; only what needs the plugin stops: [config](../architecture/config.md#decisions).
