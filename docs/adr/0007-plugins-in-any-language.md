# 0007. Plugins in any language: one contract, three transports

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Authors should write a tool in whatever language suits it: a Go binary, a Node script, an existing MCP server.
- The hub and built-in plugins are Python.
- A plugin on another machine can't run in the hub's process anyway.

## Decision

The contract is language-neutral: the commands and events of [0004](0004-commands-run-as-jobs.md), plus job messages `invoke`, `progress`, `result` and `cancel`. Transports are separate from it:

```mermaid
flowchart LR
    P[Python plugin] -->|in process, sdk| R["Hub: commands and events"]
    X[Plugin in any language] -->|Poltergeist protocol| R
    M[MCP server] -->|MCP client adapter| R
```

| Transport | For |
|---|---|
| In process | Python plugins through `poltergeist-sdk` |
| Poltergeist protocol, JSON over WebSocket | Any language. An external plugin is a [node](0001-hub-and-nodes-are-roles.md) with the capabilities `tools` and `events` |
| MCP | Existing MCP servers become tools |

- Only JSON types cross the contract: ISO 8601 durations (`PT5M`) and timestamps with an offset, never Python objects.
- Pydantic models in `poltergeist-protocol` are the source of truth. Their JSON Schema is committed, CI checks it's current, and other languages generate types from it.

## Consequences

- **Gain:** a tool in any language, on any machine.
- **Gain:** every MCP server is a ready tool for Polter.
- **Cost:** the protocol is a public API with strict semver.
- **Cost:** MCP tools can't publish events; the adapter wraps their calls as jobs.

## Alternatives

| Option | Why not |
|---|---|
| WebAssembly plugins | The sandbox is appealing, but network and device access is awkward |
| An SDK per language up front | Upkeep for languages nobody uses yet; generated types cover most needs |
| gRPC | Needs HTTP/2 and codegen; JSON over WebSocket also works in browsers and on microcontrollers |

## Updates

- 2026-12-14: Audio travels as binary WebSocket frames between the JSON messages: base64 in JSON would add a third. See [node](../architecture/node.md#protocol).
