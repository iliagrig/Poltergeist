# 0017. Conversations: a memory per node and follow-ups without the name

- **Status:** Proposed
- **Date:** 2026-12-17

## Context

- Each turn stands alone: «а в Лондоне?» after the weather in Paris means nothing to the agent, and every phrase needs «Феликс».
- People talk on: a related question, an answer to Felix's question, a thanks.
- Without echo cancellation a node can't hear while it speaks. Once the answer has played, it can.
- A phrase after an answer may be meant for someone else in the room. No ready model tells who it's for; an LLM that reads the conversation can judge from the text.
- Audio leaves a node only after the wake word ([0016](0016-wake-words-baked-and-rated-per-word.md)). Hearing the room after an answer sends speech to cloud STT without it.

## Decision

| What | Rule |
|---|---|
| Memory | Each node's last 10 minutes, at most 20 turns: phrases and replies as text, in the hub's memory |
| Who reads it | The agent. The fast path matches the phrase alone |
| Follow-ups | After each spoken answer, the node hears the room 8 s more. Speech that starts within them is a follow-up |
| Who judges a follow-up | The agent, from its text and the conversation; when in doubt, silence. The fast path never answers one |
| What leaves the node | Also a follow-up's audio, from 0.3 s before its speech. The household agreed on 2026-12-17 |

## Consequences

- **Gain:** «а в Лондоне?» works, Felix may ask back, and a conversation needs the name once.
- **Cost:** talk near a node right after an answer reaches cloud STT and the LLM: minutes, cents and privacy. Felix sometimes answers someone else or misses a follow-up; [evals](../architecture/agent.md#evals) bound both. A follow-up always takes the agent: ~0.6 s more than the fast path.

## Alternatives

| Option | Why not |
|---|---|
| Each turn alone | The name every time, and no «а в Лондоне?» |
| Listen only after a question back | Misses «а в Лондоне?» |
| An acoustic model of who's addressed | Needs recordings of household talk, of both kinds. Later, with consent |
| One memory per home | Rooms hold separate conversations |
| Memory on disk | 10 minutes don't outlive a restart worth keeping |
