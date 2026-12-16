# 0011. AGPL for the platform, Apache-2.0 for its contracts

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- The code is open, and nobody should take it closed. A modified hub run as a service must stay open too.
- The author keeps the right to build commercial offerings on it.
- Plugin and client authors shouldn't need copyleft just to talk to the hub.

## Decision

| Part | License |
|---|---|
| `sdk`, `protocol` | Apache-2.0 |
| Everything else: hub, node, built-in plugins, tooling | AGPL-3.0-only |

- Under the AGPL, whoever runs a modified version as a network service must publish the changes.
- Clients, nodes and out-of-process plugins are separate programs that only use the Apache-2.0 contracts, so they may use any license. In-process plugins run inside the AGPL hub.
- Outside contributors sign a CLA that lets the author relicense their code. It is set up before the first outside contribution, and it keeps dual licensing (AGPL or commercial) possible.
- Dependencies must allow commercial use and relicensing: permissive licenses and file-level copyleft (MPL-2.0) are fine. GPL code and non-commercial models need a decision first.

## Consequences

- **Gain:** forks run as a service stay open.
- **Gain:** the author can sell commercial licenses.
- **Gain:** plugin and client authors face no license barrier.
- **Cost:** some companies avoid AGPL code entirely.
- **Cost:** a CLA adds friction for contributors.
- **Cost:** two licenses in one repo. Each package declares its own, and `tests/repo/` checks it.

## Alternatives

| Option | Why not |
|---|---|
| MIT | Anyone may ship it closed |
| GPL-3.0 | Running it as a service isn't distribution, so changes may stay closed |
| PolyForm Noncommercial, BSL | Not open source; deters contributors |
| AGPL for everything | Pushes plugin and client authors toward AGPL |

## Updates

- 2026-12-16: the wake word tool and the models it makes are Apache-2.0, so anyone may reuse them: [0016](0016-wake-words-baked-and-rated-per-word.md).
