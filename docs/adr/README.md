# Architecture decisions

| # | Decision | Status |
|---|---|---|
| [0001](0001-hub-and-nodes-are-roles.md) | Hub and nodes are roles | Accepted |
| [0002](0002-microkernel.md) | Microkernel: a small hub, everything else a plugin | Accepted |
| [0003](0003-ports-and-adapters.md) | Ports and adapters | Accepted |
| [0004](0004-commands-run-as-jobs.md) | Commands run as jobs, events report facts | Accepted |
| [0005](0005-streaming-voice-pipeline.md) | Streaming voice pipeline | Accepted |
| [0006](0006-agent-loop-over-commands.md) | Agent: a loop over commands, long work in the background | Accepted |
| [0007](0007-plugins-in-any-language.md) | Plugins in any language: one contract, three transports | Accepted |
| [0008](0008-providers-with-fallbacks.md) | Providers with fallbacks | Accepted |
| [0009](0009-config-as-typed-schema.md) | Config as a typed schema | Accepted |
| [0010](0010-python-core-in-uv-workspace.md) | Python core in a uv workspace | Accepted |
| [0011](0011-agpl-platform-apache-contracts.md) | AGPL for the platform, Apache-2.0 for its contracts | Accepted |

## Rules

1. Copy [template.md](template.md) to `NNNN-topic.md` with the next number and add it to the table.
2. An accepted record is never edited. To change a decision, write a new record and set the old one's status to `Superseded by` with a link to the new one.
3. A decision is worth a record if reverting it would touch many packages or plugins.
