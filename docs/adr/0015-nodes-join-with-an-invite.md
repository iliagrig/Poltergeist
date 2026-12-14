# 0015. Nodes join with an invite and keep their own token

- **Status:** Proposed
- **Date:** 2026-12-14

## Context

- A hub on a VPS takes nodes from the internet ([deployment](../architecture/deployment.md)). Today only an SSH tunnel reaches it.
- A node may hear the house and, with the smart home, run commands in it.
- Nodes are Macs and Pis, later microcontrollers and other languages ([0007](0007-plugins-in-any-language.md)): proof of identity must fit any WebSocket client.
- Whoever sets a node up does it rarely and shouldn't need to copy secrets or edit files on two machines.
- One Mac runs hub and node without any config today.
- Servers often run a reverse proxy with automatic certificates already, as ours runs Caddy.

## Decision

- Every node proves who it is with its own random token, sent in the WebSocket handshake: `Authorization: Bearer <token>`. The hub checks it before the WebSocket opens.
- A node gets its token by joining: `polter invite` on the hub prints `polter-node join <url> <code>`, and running that on the node trades the code for a token. A code is good once, for 10 minutes.
- The hub keeps each token's SHA-256 in its state directory and writes it itself: joining and removing need no file edits or restarts.
- A node on the hub's machine takes a token from the hub's files, readable by the hub's user only: one Mac needs no setup.
- TLS ends at a reverse proxy in front of the hub; the hub speaks plain WebSocket.

## Consequences

- **Gain:** the hub can face the internet: a stranger gets 401 before any message is read.
- **Gain:** a node joins with two commands, the second printed by the first; what crosses between machines expires in 10 minutes.
- **Gain:** removing a node revokes its token alone and drops its connection.
- **Gain:** any WebSocket client can join, an ESP32's too: a header and two messages.
- **Cost:** the hub keeps state for the first time: a volume in Docker. Losing it means every node joins again.
- **Cost:** without a proxy, tokens cross the home network in clear. A hub on a LAN accepts that, as Home Assistant does over plain HTTP.
- **Cost:** joining adds a message to the protocol, `welcome`.

## Alternatives

| Option | Why not |
|---|---|
| Tokens copied by hand: a hash into `hub.toml`, the token into the node's `.env` | Five steps on two machines, a long-lived secret to copy, a restart for every change |
| The node asks, the admin approves it on the hub | Strangers can ask too, and the admin must tell their own node from theirs |
| The network decides: LAN only, an SSH tunnel, a VPN such as WireGuard or Tailscale | Every node needs the tunnel or VPN client, and a microcontroller has none |
| One token for all nodes | Revoking one node changes them all, and any node can take another's name |
| Client certificates, mTLS | A CA to run, certificates to issue and renew, and the proxy must pass the client's identity on |
| OAuth, JWT, short-lived tokens | An issuer and refresh flows, for a node that has no user to log in |
| TLS in the hub | Its own certificates and renewals, while port 443 is usually taken already |
