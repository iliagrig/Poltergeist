# 0010. Python core in a uv workspace

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

A voice turn spends its time in the network and the models, not in the code that connects them:

| Stage | Typical time |
|---|---|
| Detecting the end of speech | 200–300 ms |
| STT | 100–300 ms |
| LLM to first token | 300–600 ms |
| TTS to first sound | 100–200 ms |
| Hub code: routing, events, validation | under 5 ms |

The voice and ML stack (wake word, VAD, STT, TTS, LLM SDKs, MCP) ships for Python first. Its heavy parts already run in native code: faster-whisper on CTranslate2, Piper and openWakeWord on onnxruntime.

## Decision

- Python 3.14 for the hub, the node, `sdk`, `protocol` and built-in plugins, checked by mypy `--strict`.
- Python is the language of the core, not of the ecosystem: nodes and plugins may use any language ([0007](0007-plugins-in-any-language.md)).
- CPU-heavy work runs in native libraries or separate processes, never in pure-Python loops.
- A measured hot spot moves to Rust, through PyO3 or as a separate node.
- One repo, one uv workspace, a package per platform part and per plugin: see [repository.md](../architecture/repository.md).

## Consequences

- **Gain:** the whole voice stack is one import away.
- **Gain:** plugin authors get a language the smart-home community already knows.
- **Gain:** a change across `sdk`, the hub and plugins is one PR.
- **Cost:** a Python process takes tens of MB: fine on a Pi, too much for a microcontroller, so those run nodes in other languages.
- **Cost:** the GIL limits CPU work in one process, hence separate processes.
- **Cost:** one lockfile, so all packages must agree on each dependency's version.

## Alternatives

| Option | Why not |
|---|---|
| Go | Great concurrency and single binaries, weak voice and ML libraries |
| Rust | Fastest, but slow to iterate and a smaller voice ecosystem |
| TypeScript | Good async, weak local ML |
| A repo per package | A cross-package change becomes several PRs |
