# 0001. Hub and nodes are roles

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Microphones and speakers sit in rooms. STT, the LLM and state need a stronger machine.
- Deployments differ: everything on one laptop, a hub on a VPS with a Raspberry Pi at home, a home server with no internet.
- More clients will come: a phone app, an admin panel, microcontroller satellites, plugins in other languages.

## Decision

Two roles. A role is a process, not a machine.

| Role | Does | Count |
|---|---|---|
| Hub | Dialog, agent, commands, state, plugins | One |
| Node | Any connection that declares its capabilities | Many |

```mermaid
flowchart LR
    K["Kitchen Pi<br/>audio_in, audio_out, wake_word"] <--> H[Hub]
    P["Phone<br/>text, notify"] <--> H
    G["Go plugin<br/>tools"] <--> H
    A["Admin panel<br/>config, events"] <--> H
```

- Nodes stay thin: wake word, VAD, audio in and out, local devices. No dialog logic.
- Hub and node may share a process, a machine or talk across the internet. Topology is config.
- Every node speaks one protocol. A new kind of client is a new set of capabilities, not a new API.

## Consequences

- **Gain:** moving the hub from a VPS to a home server is a config change.
- **Gain:** one protocol serves speakers, phones, the admin panel and plugins.
- **Cost:** no hub, no assistant. A cloud hub can't work offline; a home hub can. The dialog core is kept a library, so a node could embed it later.
- **Cost:** audio crosses the network, so the link to the hub sets a latency floor.

## Alternatives

| Option | Why not |
|---|---|
| Every speaker runs the full stack | Duplicated state and config; a Pi can't run a good LLM |
| Peer-to-peer nodes | No single owner of state; hard to coordinate |
| A cloud service | No privacy, no offline, not self-hosted |
