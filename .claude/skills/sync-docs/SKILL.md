---
name: sync-docs
description: Updates Poltergeist's docs to match the staged changes, so each commit carries its own doc updates. Run it before every `git commit` in this repository (a hook rejects commits it hasn't approved), and whenever the user asks to check, refresh or fix the docs.
---

# Sync docs

Readers trust docs, so a stale doc does more harm than a missing one. Before each commit, make the staged change carry the doc updates it calls for.

## Steps

1. **Read the staged change**: `git diff --cached --stat`, then `git diff --cached`.
2. **List the facts it changes** that a doc could state: names and paths, commands, config keys, dependency rules, the public API of `sdk` and `protocol`, behavior users notice, setup steps. If it changes only internals, go to step 5.
3. **Find every place that states them**:
   - the doc that owns the topic, see [Where facts live](#where-facts-live);
   - `git grep -n -e '<old value>'` for each renamed or removed name, path or command. Search the whole repo: code comments point to docs too.
4. **Edit**, following CLAUDE.md § Writing:
   - fix what the change made wrong;
   - add a new fact to the doc that owns its topic, in that doc's style, only if a reader would miss it;
   - delete docs of removed things.

   Leave unrelated text alone. If a doc contradicts the change and the doc looks right, stop and tell the user: the code may be the bug.
5. **Stage and approve**: `git add <edited docs>`, then `.claude/skills/sync-docs/scripts/gate.sh approve`. The approval covers exactly what is staged; staging anything else voids it.
6. **Report** in one line: the docs you updated, or "docs up to date".

## Where facts live

| Doc | Owns |
|---|---|
| `README.md` | What Poltergeist is, status, quick start |
| `CLAUDE.md` | How Claude works here: commands, commit and writing rules |
| `docs/` | One topic per folder, see the [layout](../../../docs/architecture/repository.md#layout) |
| `docs/architecture/` | How each part works: flows, API, answers to the design checklist |
| `docs/adr/` | Decisions. Change an accepted ADR only as its [rules](../../../docs/adr/README.md#rules) allow |
| `docs/reference/` | Generated. Rerun the generator, never edit by hand |

If the change makes an architecture decision that no ADR records, say so in the report. Writing the ADR is a separate step.
