# Deployment

How a role gets onto a machine: as a container image for amd64 and arm64 ([0014](../adr/0014-roles-ship-as-container-images.md)). Today: the hub's image on a VPS, a node at home reaching it through an SSH tunnel.

## Goal

```
server$ cd /opt/poltergeist   # compose.yaml, hub.toml and .env, from deploy/examples/cloud-hub
server$ docker compose up -d
server$ docker compose logs -f
hub-1  | polter: nodes connect to ws://127.0.0.1:8765
hub-1  | mac connected
hub-1  | mac > который час
hub-1  | mac < Сейчас 14:05.
hub-1  | mac: turn 1: text in 0.31 s, first audio in 0.52 s, round trip 41 ms
```

```
mac$ ssh -N -L 8765:127.0.0.1:8765 server   # the tunnel; keep it open
mac$ uv run polter-node                      # unchanged: the tunnel is its default hub
polter-node: connected to ws://127.0.0.1:8765 as mac
Enter: talk, a pause: done, Ctrl-D: quit
listening…
turn 1: first audio in 0.58 s
```

The timings are the voice turn's: [voice](voice.md#latency).

## Flow

```mermaid
flowchart LR
    subgraph M[Mac at home]
        N[polter-node] -->|"ws://127.0.0.1:8765"| C["ssh -L"]
    end
    subgraph V["VPS, arm64"]
        D[sshd] -->|"127.0.0.1:8765"| H["hub container<br/>host network"]
    end
    C == "SSH, port 22" ==> D
    H --> G[Gladia]
    H --> E[ElevenLabs]
```

The hub listens on loopback only until node tokens ([node](node.md#decisions)). On the host network its loopback is the server's, so the tunnel is the only way in.

How an image gets built:

```mermaid
flowchart LR
    P[PR or main] --> A["amd64 runner:<br/>poe check, build, smoke test"]
    P --> R["arm64 runner:<br/>poe check, build, smoke test"]
    A -->|main only| G["ghcr.io/iliagrig/poltergeist-hub<br/>one tag, both architectures"]
    R -->|main only| G
```

[`smoke-test.sh`](../../deploy/docker/smoke-test.sh) runs the image locked down, as compose does: `polter config check` passes, and a node says hello and stays connected.

## The image

`deploy/docker/hub.Dockerfile` builds it with uv from the lockfile; uv itself stays out of the image. Layers go from the rarest change to the most frequent, so an update of our code alone pulls a few MB:

| Layer | Holds | Changes with |
|---|---|---|
| Base | `python:3.14-slim-trixie`, pinned by digest | A new digest |
| Packages | Third-party packages of the hub and the built-in plugins it runs. No node, no Silero, no dev tools | `uv.lock` |
| Models | Fetched at build by `polter prepare`: the image starts without downloads | A model's pinned revision |
| Our code | The hub, `runtime`, `sdk`, `protocol`, the plugins | Every commit |

It runs as user 10001 and reads its config from `/config/poltergeist/hub.toml`, mounted from the host. A layer whose files didn't change keeps its digest, so an update doesn't pull it: CI keeps the build cache, and model files get fixed times.

1.1 GB unpacked, 0.5 GB to pull: packages 0.58 GB, half of it lingua's language models; the embedding model 0.3 GB; our code 1 MB.

`polter prepare` starts what `polter hub` starts, so each plugin fetches its models, and exits. Keys aren't needed: a provider without its key stays off.

[`deploy/examples/cloud-hub`](../../deploy/examples/cloud-hub/) runs it: `compose.yaml` on the host network, locked down as [decided](#decisions), with `hub.toml` and `.env` beside it. Every step, updates included: [the guide](../guides/cloud-hub.md).

## On our VPS

| What | Where |
|---|---|
| Docker | 29.10 and Compose 5.8, from Docker's own apt repository |
| `/etc/docker/daemon.json` | `"ip": "127.0.0.1"`: a published port listens on loopback unless it names an address. Logs rotate at 2 × 5 MB |
| `compose.yaml`, `hub.toml` | `/opt/poltergeist` |
| Keys | `/opt/poltergeist/.env`, readable by root only |

Docker adds the `docker0` bridge and its iptables chains, and turns IP forwarding on with the `FORWARD` policy set to `DROP`. The server has no firewall and forwards nothing today, so its other services don't notice. No port opens.

## Latency

A hub on the VPS is closer to its providers and one round trip from home:

| From | To the VPS | Gladia, TCP connect | ElevenLabs, TCP connect |
|---|---|---|---|
| The VPS | | 105 ms | 6 ms |
| The Mac, away from home | 33–276 ms, 95 on average | 308 ms | 208 ms |
| The Mac, at home | To measure | | |

A turn through the tunnel, from a 5 s recorded phrase sent in real time five times, counted from `phrase_end` ([timings](voice.md#latency)):

| Measured on | Text | First audio |
|---|---|---|
| The hub on the VPS | 0.06–0.09 s | 0.19–0.27 s; 0.41 s on a new ElevenLabs connection |
| The node, the Mac away from home, ping 76–160 ms | | 0.34–0.40 s; 0.55 and 0.73 s when the link stalled |

- The hub hears sooner than on the Mac, where text took 0.12–0.14 s.
- The link adds 0.1–0.15 s, and its stalls up to 0.5 s.
- From home: ten spoken phrases, to measure.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| How the hub ships | A clone and systemd · a container image · a PyPI package | An image: [0014](../adr/0014-roles-ship-as-container-images.md) |
| Base image | `python:3.14-slim` · Alpine · distroless | Slim: onnxruntime, lingua and tokenizers ship glibc wheels, which Alpine's musl can't load. Distroless has no Python 3.14 and no shell to debug in |
| Models | Downloaded at first start into a volume · in the image | In the image: it starts offline and writes nothing. Its own layer, so updates don't pull it again |
| Network | A bridge and a published port · the host's | The host's: in a bridge the hub's loopback is the container's own, unreachable from the server, and the hub refuses any other address until tokens. With tokens, a bridge behind Caddy. Docker runs host networking on Linux only, so a Mac runs the hub with uv |
| Registry | Docker Hub · GHCR | GHCR: next to the repo, CI pushes with its own token, no pull limits for public images |
| Tags | `latest` · `main` and `sha-…` · versions | `main` and `sha-…` until the first release: `main` follows the branch, `sha-…` pins a commit to roll back to |
| Building arm64 | QEMU on an amd64 runner · a native arm64 runner | Native, `ubicloud-standard-2-arm`: as fast as amd64, and the same runner runs the tests on arm64 |
| Keys | Baked in · `env_file` · Docker secrets | `env_file`: the hub reads keys from the environment ([0009](../adr/0009-config-as-typed-schema.md)). Secrets would need the hub to read files |
| Hardening | Docker's defaults · locked down | Locked down: user 10001, a read-only root, no capabilities, no new privileges. The hub writes nothing |
| Memory | Unlimited · `mem_limit` | 1.5 GB: the hub takes 0.8 GB idle on a Mac, and a leak mustn't starve a server's other services |
| Logs | json-file, rotated · journald | json-file, rotated in `compose.yaml`: works on any host, `docker compose logs` reads it |
| Docker on our VPS | Docker's own repo · Ubuntu's packages · Podman | Docker's own repo: the newest Docker and Compose, as Docker's docs install them, and apt updates them. Podman runs the same image |
| How the node reaches it | Open the port · an SSH tunnel · Caddy with `wss://` | An SSH tunnel until node tokens: nothing new listens on the internet, and the node keeps its default URL. Caddy at `polter.srv.iliagrig.com` comes with tokens |
| Updates | By hand · Watchtower · CI deploys | By hand: one command. Auto-updates need releases first |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | Doesn't apply |
| Time: zones, daylight saving | Servers run in UTC; `[hub] timezone` says the home's. Timings use each machine's own clock |
| Errors: what the user hears, what the logs get | Errors and crashes go to the container's log. Docker restarts a crashed hub, waiting longer each time, up to a minute. `docker compose run --rm hub config check` finds config errors before a restart. While the hub or the tunnel is down, the node says the hub is unreachable |
| Offline: what works without internet | Nothing: a cloud hub needs internet at both ends ([overview](overview.md#where-it-runs)). The image needs none to start |
| Users: who asked, what they may do | Whoever can SSH to the server reaches the hub, as root can anyway |
| Security: untrusted input, secrets | Nothing listens beyond loopback; SSH authenticates the tunnel. The container runs locked down, [above](#decisions). Keys live in a root-only file on the server, never in the image or the repo |
| Latency: how long, against which budget | One round trip from home on top of the [voice turn](voice.md#latency), while STT and TTS get closer: [above](#latency) |
| Config: what is configurable | `hub.toml` and `.env` beside `compose.yaml`; the image tag |
| Tests: how we check it, evals included | CI on amd64 and arm64: `poe check`, then the image built and smoke-tested on each. By hand: the hub on the VPS, ten phrases from home through the tunnel |
| Plugin authors: what they have to write | A plugin fetches its models when its provider starts, so `polter prepare` bakes them in. At runtime the file system is read-only. A Python plugin outside the repo gets a derived image ([0014](../adr/0014-roles-ship-as-container-images.md)) |

## Out of scope

- Node tokens, TLS and a Caddy route to the hub: the next step, replacing the tunnel and host networking.
- The node's image: with the Pi, where audio devices go into the container.
- Releases, version tags and auto-updates.
- Deploying from CI.
- Backups and monitoring: the hub keeps no state yet.
