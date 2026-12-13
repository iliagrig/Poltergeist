# 0002. Microkernel: a small hub, everything else a plugin

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

Polter will keep gaining features: skills, device integrations, speech and LLM providers, notification channels. If each one is wired into the core, every feature touches it and the core grows without limit.

## Decision

The hub is a kernel. Every feature is a plugin, built-in ones included.

| Kernel owns | Plugins provide |
|---|---|
| Plugin lifecycle | Skills: commands and their logic |
| Commands, jobs, events | Providers: STT, TTS, LLM, wake word |
| Sessions and the agent loop | Devices: Tuya, Zigbee, … |
| Config and storage ports | Notifiers: phone push, messengers, … |

- Plugins plug into extension points defined in `poltergeist-sdk`. Python plugins are found through entry points and enabled in config.
- Built-in plugins in `plugins/` get no private API: they use the same sdk as third-party ones.
- Plugins never import each other. They cooperate through commands and events.

## Consequences

- **Gain:** a feature is added or removed without touching the kernel.
- **Gain:** built-in plugins keep the sdk honest: if it's awkward for us, it's awkward for everyone.
- **Cost:** the sdk is a public API. Breaking it takes a major version, so extension points need care up front.
- **Cost:** one more indirection between a feature and the code that runs it.

## Alternatives

| Option | Why not |
|---|---|
| Features inside the hub | The core grows with every feature; none can be removed cleanly |
| A service per feature | Too much to deploy and run for one home |
| Plugins with full access to hub internals | Every hub refactor breaks plugins |
