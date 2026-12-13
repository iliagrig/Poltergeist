# 0006. Agent: a loop over commands, long work in the background

- **Status:** Accepted
- **Date:** 2026-12-13

## Context

- Requests take several steps: "turn everything off and wake me at 7".
- Some tasks take minutes, like comparing train tickets. The speaker must stay free meanwhile.
- The LLM is the least predictable part, so its behavior needs measuring.

## Decision

**Loop.** LLM → tool calls → commands run in parallel → results → LLM, until an answer or a limit.

**Tools are commands** from [0004](0004-commands-run-as-jobs.md), filtered to those the actor may run. There is no separate tool API.

**Output is a stream of events:** text delta, tool started, tool finished, done. Voice, chat and the admin panel subscribe to the same stream. The agent knows nothing about audio.

**Limits** per run: steps, time, cost. Hitting one cancels the run.

**Long work goes to a background job** with its own agent loop:

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node
    participant A as Agent
    participant J as Background job
    U->>N: Find train tickets to Vienna for the weekend
    N->>A: turn
    A->>J: start
    A-->>N: On it, I'll let you know
    Note over J: own agent loop, minutes
    J-->>N: job.succeeded, as a notification to a node or the phone
```

The agent is a library in the hub's `application` layer. The LLM is a provider plugin.

## Consequences

- **Gain:** the LLM, phrase templates and the admin panel share one set of actions.
- **Gain:** a long task never blocks the speaker.
- **Gain:** event streams double as traces for debugging and evals.
- **Cost:** LLM output varies between runs, so `evals/` gates prompt and model changes.
- **Cost:** a background job that needs input asks through its `waiting` state and a notification.

## Alternatives

| Option | Why not |
|---|---|
| An agent framework (LangChain, LangGraph) | Its abstractions fight our streaming, cancellation and jobs; the loop itself is small |
| One LLM call per turn | No multi-step requests |
| A separate tool registry for the LLM | Duplicates commands |
