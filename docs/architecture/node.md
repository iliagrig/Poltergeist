# Node

Polter's ears and mouth in a room, later its hands: it records a phrase, streams it to the hub and plays the answer. Understanding stays on the hub ([0001](../adr/0001-hub-and-nodes-are-roles.md)).

## Goal

Two terminals on one Mac; the node's moves to a Raspberry Pi later:

```
$ uv run polter hub
polter: nodes connect to ws://127.0.0.1:8765
mac connected
mac > который час
mac < Сейчас 14:05.
```

```
$ uv run polter-node
polter-node: connected to ws://127.0.0.1:8765 as mac
Enter: talk, a pause: done, Ctrl-D: quit
listening…        # Enter, "который час", a pause; the answer plays
```

## Flow

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node
    participant H as Hub
    N->>H: hello: mac, audio_in, audio_out
    U->>N: Enter, "который час"
    N->>H: phrase_start 1
    loop every 0.1 s
        N->>H: audio
    end
    Note over N: VAD: a 0.5 s pause
    N->>H: phrase_end 1
    Note over H: STT → turn → TTS
    H->>N: speak 1, 24 kHz
    loop as TTS synthesizes
        H->>N: audio
        N-->>U: speaker
    end
    H->>N: turn_end 1
```

- The node streams the phrase as it's recorded: STT hears it while the user speaks.
- The phrase ends on the node, where the mic and VAD are ([0005](../adr/0005-streaming-voice-pipeline.md)).
- The node plays the answer as it arrives.
- Text stays on the hub, in its console and log: a speaker doesn't read.

Where the parts live:

```mermaid
flowchart LR
    subgraph N[polter-node]
        K["mic, speaker, Enter"] --- P["phrase end:<br/>VAD, pause"]
    end
    subgraph H[polter hub]
        L[node link] --> V["voice turn:<br/>STT, Assistant, TTS"]
    end
    P <-->|WebSocket| L
```

`packages/runtime` loads plugins and config for both. Each role runs the plugins for its ports, Silero on the node, Gladia and ElevenLabs on the hub; a role's file that sets another's plugin is an error.

## Capabilities

A node declares what it can do and gets only those messages:

| Capability | Node sends | Node gets | When |
|---|---|---|---|
| `audio_in` | A phrase's audio | The end of its turn | Now |
| `audio_out` | | The answer's audio | Now |
| `tools` | Results of commands | Commands to run: `invoke`, `cancel` ([0007](../adr/0007-plugins-in-any-language.md)) | With the smart home |
| `events` | Changes, such as a lamp switched by hand | | With the smart home |

The hub decides which node runs a command; it needn't be the one that heard it. "Turn off the kitchen light", said in the bedroom, runs on the node that reaches the kitchen lamp.

## Protocol

JSON messages and binary audio frames over one WebSocket, subprotocol `poltergeist.v1`:

```
node → hub  {"type": "hello", "node": "mac", "capabilities": ["audio_in", "audio_out"]}
node → hub  {"type": "phrase_start", "turn": 1}
node → hub  binary: 16-bit mono PCM at 16 kHz, 0.1 s a frame
node → hub  {"type": "phrase_end", "turn": 1}
hub → node  {"type": "speak", "turn": 1, "sample_rate": 24000}
hub → node  binary: 16-bit mono PCM at that rate
hub → node  {"type": "turn_end", "turn": 1, "failed": false}
```

- The node connects; the hub never dials a node. A hub on a VPS reaches a home node through NAT, with no ports open at home.
- The node numbers turns, one at a time: the next `phrase_start` waits for `turn_end`.
- Binary frames belong to the open phrase or the open `speak`. Nothing heard: `turn_end` without `speak`.
- `failed`: the hub couldn't answer aloud. The node says so its own way: a message on the Mac, a beep on a Pi.
- Anything else is a protocol error: the hub closes the connection with a reason the node prints.
- Pydantic models in `poltergeist-protocol` define the messages; hub and node both import them.

## Connection

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Connecting
    Connecting --> Ready: hello
    Connecting --> Connecting: refused, again in 1 s doubling to 10 s
    Ready --> Turn: Enter
    Turn --> Ready: turn_end
    Ready --> Connecting: link lost
    Turn --> Connecting: link lost
```

How a lost link is noticed:

| Failure | Noticed by | Within |
|---|---|---|
| The hub restarts or crashes | Node: the connection closes | At once |
| The link dies silently: Wi-Fi, the router, the VPS's network | Both: a WebSocket ping goes unanswered | 20 s: a ping every 10 s, 10 s for its pong |
| The same, mid-phrase | Node: its ping at `phrase_start` goes unanswered | 3 s, while the user still talks |
| The hub hangs mid-turn | Node: nothing from the hub after `phrase_end` | 10 s |

- A lost link ends the turn on both sides: the node stops recording or playing and says the hub is unreachable; the hub cancels STT and TTS.
- Offline, Enter gets "hub unreachable" at once, without recording.
- Pings also keep an idle link open: routers and proxies drop a silent connection, some after 60 s.
- A second connection under a node's name replaces the first: a node that changed networks is back before the hub notices its old link is dead.
- The hub ends any phrase at 15 s, as the node does, and closes a connection that sends no `hello` within 5 s.
- The hub logs each node's round trip, measured by its pings: a slow link shows in the log.

## Config

Each role reads its own file in `~/.config/poltergeist/`: the hub `hub.toml`, the node `node.toml` ([config](config.md)). On one Mac, neither is needed.

```toml
# node.toml
[node]
name = "kitchen"             # default: this computer's name
hub = "ws://127.0.0.1:8765"  # default

[voice]
pause = 0.5

[plugins.silero]
threshold = 0.5
```

```toml
# hub.toml
[hub]
listen = "127.0.0.1:8765"  # default; loopback only until node tokens exist
```

## Latency

| Link | Adds to a turn |
|---|---|
| One machine | ~0 |
| Network | One round trip: `phrase_end` up, the first audio down |

- Mac to the VPS: 81–112 ms, from a network that took 84–173 ms to reach 1.1.1.1. To measure again from home.
- On a VPS, STT and TTS calls leave a data center, not home Wi-Fi: [voice latency](voice.md#latency) to measure there.
- PCM takes 256 kbit/s up and 384 down, during a turn only.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| Who connects | The hub dials nodes · nodes dial the hub | Nodes: a hub on a VPS can't reach into a home network. One outgoing connection crosses NAT with no open ports |
| Wire format | JSON with base64 audio · JSON plus binary frames · a second connection for audio | JSON plus binary frames: base64 adds a third; a second connection doubles setup and reconnects. Refines [0007](../adr/0007-plugins-in-any-language.md) |
| Audio codec | PCM · Opus | PCM: no codec on the Pi, and 256 kbit/s is little for home internet. Opus if the measured link needs it |
| Protocol version | A field in `hello` · a WebSocket subprotocol | Subprotocol `poltergeist.v1`: the handshake refuses a mismatch and any other WebSocket client before a message is read |
| WebSocket library | websockets · aiohttp · an ASGI server | websockets (BSD-3-Clause): Gladia's plugin already uses it, it serves and connects, and its client reconnects with backoff. Compression off: deflate costs CPU and barely shrinks audio. An ASGI server comes with the admin panel |
| Where the phrase ends | Node · hub | Node: the mic and VAD are there, as [0005](../adr/0005-streaming-voice-pipeline.md) says |
| What the hub sends back | Text, language and audio · audio and the end of the turn | Audio and the end of the turn: a speaker doesn't read. A node with a screen will declare `text` |
| Turn numbers | None · the node's counter | The node's: logs match an answer to its phrase, and barge-in will cancel by number |
| Same name connects twice | Refuse · replace | Replace: a restarted node reconnects before the old link times out |
| Liveness | Own heartbeat messages · WebSocket ping and pong | Ping and pong: part of WebSocket itself, so every library answers them, microcontrollers' too. Every 10 s, not websockets' 20: a silent drop is found in 20 s, for a few bytes a second |
| Reconnecting | websockets' default, up to 60 s apart · 1 s doubling to 10 s | Up to 10 s: a node is back within 10 s of its hub, and a home has too few nodes to stampede it |
| A phrase lost with the link | Resend it after reconnecting · drop it | Drop: the user hears at once that the hub is unreachable. An answer seconds late is worse than saying it again |
| Code both roles need | Duplicated · in `sdk` · a `runtime` package | `runtime`: plugins and config load the same way in both, `sdk` is the plugin API under strict semver, and hub and node never import each other |
| Config files | One shared · one per role | One per role: each role checks every setting it reads. A shared file would make each skip the other's sections, typos included |
| `polter voice` | Keep, hub and node in one process · remove | Remove: one way to talk; two terminals on one Mac |
| Node command | `polter node` · `polter-node` | `polter-node`, from `poltergeist-node`: a Pi installs only the node |
| Where the hub listens | Any address · loopback until node tokens | Loopback until tokens and TLS: anyone reaching the port could talk to Polter. Remote nodes use an SSH tunnel until then |
| Node name | Configured · the computer's name | The computer's name, lowercased, up to its first dot; `[node] name` overrides it |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | Doesn't apply: a node carries audio, not words |
| Time: zones, daylight saving | Doesn't apply |
| Errors: what the user hears, what the logs get | A failed stage: the hub prints and logs it, the node gets `failed` and says so. A lost link: the node prints it and reconnects; a phrase without a hub isn't recorded. A protocol error closes the connection with the reason on both sides. A mic that sends only silence: the node says where to allow it |
| Offline: what works without internet | A node needs its hub. A hub on the same Mac or at home needs no internet to reach it |
| Users: who asked, what they may do | The node is the actor: `Actor(node="kitchen")`. Per-user voices come with users |
| Security: untrusted input, secrets | Loopback only until node tokens and TLS. Every message is checked against its model; frames over 64 KiB and phrases over 15 s are cut off. Nodes are trusted once connected |
| Latency: how long, against which budget | One round trip to the hub, [above](#latency): ~0 on one machine |
| Config: what is configurable | `node.toml`: `[node] name, hub`, `[voice] pause`, the VAD plugin's settings. `hub.toml`: `[hub] listen` |
| Tests: how we check it, evals included | The messages' models. Hub and node, each against a fake peer over a real WebSocket on localhost. End to end: a hub and a node in one test with fake mic, speaker, STT and TTS. Lost links: a proxy in the test cuts or freezes the link, idle and mid-turn, with short timeouts. By hand: two terminals on a Mac; a bad network from macOS's Network Link Conditioner |
| Plugin authors: what they have to write | Nothing new: VAD plugins run on the node unchanged |

## Out of scope

- Node tokens and TLS, so the hub can listen beyond loopback: next, before any public address.
- The hub on the VPS: tried through an SSH tunnel and measured from home before tokens.
- Wake word: the next stage.
- `tools` and `events`: with the smart home.
- Opus: if the measured link needs it.
- Finding the hub on the local network: `[node] hub` names it.
- The messages' JSON Schema for other languages: with the first node in another language, as [0007](../adr/0007-plugins-in-any-language.md) asks.
- Barge-in: needs echo cancellation.
- A command for a node whose link drops: with `tools`, as a job ([0004](../adr/0004-commands-run-as-jobs.md)).
