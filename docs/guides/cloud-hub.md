# Run the hub on a server

The hub in Docker on a Linux server, amd64 or arm64, behind Caddy for TLS; nodes join it by invite. How it works and why: [deployment](../architecture/deployment.md).

## Start the hub

On the server, with [Docker and Compose](https://docs.docker.com/engine/install/):

```sh
mkdir -p /opt/poltergeist && cd /opt/poltergeist
for file in compose.yaml hub.toml .env.example; do
  curl -fsSLO "https://raw.githubusercontent.com/iliagrig/Poltergeist/main/deploy/examples/cloud-hub/$file"
done
mv .env.example .env && chmod 600 .env   # then fill in the keys
```

In `hub.toml`, set the home's time zone and `url` to the hub's name, then:

```sh
docker compose run --rm hub config check
docker compose up -d
docker compose logs -f   # "polter: nodes connect to ws://0.0.0.0:8765"
```

The hub's port is published on the server's loopback only: nodes come through Caddy.

## Put Caddy in front

Point the name's DNS record at the server, then add to `/etc/caddy/Caddyfile`:

```
polter.example.com {
    reverse_proxy 127.0.0.1:8765
}
```

`sudo systemctl reload caddy`, and Caddy gets the certificate itself. Another proxy works too if it passes WebSockets on and sets `X-Forwarded-For`.

## Join a node

```sh
server$ docker compose exec hub polter invite
On the node, within 10 minutes:
  polter-node join wss://polter.example.com 7KQ2-M9XD
```

On the node's computer, once, then as usual:

```sh
uv run polter-node join wss://polter.example.com 7KQ2-M9XD
uv run polter-node
```

`docker compose exec hub polter nodes` lists the joined nodes; `polter nodes remove NAME` drops one.

No domain? Keep `ssh -N -L 8765:127.0.0.1:8765 user@server` open on the node, and join `ws://127.0.0.1:8765` instead.

## Update or roll back

```sh
docker compose pull && docker compose up -d
```

To roll back, set `image:` in `compose.yaml` to an earlier `sha-…` tag from the [package](https://github.com/iliagrig/Poltergeist/pkgs/container/poltergeist-hub).

## When something's wrong

| Symptom | Do |
|---|---|
| The node says the hub is unreachable | `curl https://polter.example.com` answers `no token` when Caddy and the hub are up; else `docker compose ps` on the server |
| The node says the hub refused the code | A code works once, for 10 minutes: `polter invite` again |
| The node stops: the hub revoked its token | It was removed, or another node joined under its name: join it again |
| The hub restarts again and again | `docker compose logs`, then `docker compose run --rm hub config check` |
| You need more detail | Add `command: ["--verbose", "hub"]` to the service in `compose.yaml` |
