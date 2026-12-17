# 0004. Commands run as jobs, events report facts

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Voice, the LLM, the admin panel, automations and other plugins all trigger the same actions.
- An action takes a millisecond (start a timer), seconds (a cloud lamp) or minutes (a background agent task).
- Callers wait differently: voice can hold about 1.5 s, the admin panel longer, an automation not at all.

## Decision

**Commands.** An action is a named command with JSON Schema arguments and result, e.g. `timers.start {"duration": "PT5M"}`. One registry serves every caller. Each call carries its actor (user and node) and a deadline.

**Jobs.** Every call becomes a job:

```mermaid
stateDiagram-v2
    [*] --> accepted
    accepted --> running
    running --> waiting: needs user input
    waiting --> running: answered
    running --> succeeded
    running --> failed
    accepted --> cancelled
    running --> cancelled
    waiting --> cancelled
```

- The caller awaits the result until its deadline. If the job isn't done by then, the caller gets "running" and the job goes on.
- Progress and the outcome are published as events.
- Scheduled and long jobs persist behind a storage port and survive restarts. A timer is a scheduled job.

**Devices.** A device command sets the *desired* state. Its job succeeds when the device *reports* that state and fails on timeout. Changes made at a wall switch arrive as events too.

**Events.** Facts in the past tense, as JSON: `timer.elapsed`, `device.state_changed`, `job.succeeded`. Publishers don't know their subscribers.

## Consequences

- **Gain:** one action, every trigger: voice, an LLM tool, an admin button, an automation.
- **Gain:** progress, cancellation and the audit trail work the same for every command.
- **Gain:** the UI shows the state a device reports, not the state we asked for.
- **Cost:** every command needs a schema.
- **Cost:** async flows are harder to follow, so every job and event carries a trace id.
- **Cost:** commands carry an actor, but nothing checks permissions yet. Users and permissions get their own ADR.

## Alternatives

| Option | Why not |
|---|---|
| Plugins call each other's functions | Couples plugins; no shared progress or cancellation |
| Blocking request and response | A slow lamp freezes the conversation |
| An external broker (Celery, Redis) | Another service to run for a single hub; the storage port leaves room for one later |

## Updates

- 2026-12-17: A scheduled job, once due, says a reply on its actor's node; jobs that run a command come with alarms and automations: [jobs](../architecture/jobs.md).
- 2026-12-17: Or it runs its plugin's handler and says what that returns: alarms ring and repeat that way, on a scheduler that stays in the hub ([jobs](../architecture/jobs.md#decisions)).
