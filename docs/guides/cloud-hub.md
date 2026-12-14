# Run the hub on a server

The hub in Docker on a Linux server, amd64 or arm64; a node at home reaches it through an SSH tunnel. How it works and why: [deployment](../architecture/deployment.md).

## Start the hub

On the server, with [Docker and Compose](https://docs.docker.com/engine/install/):

```sh
mkdir -p /opt/poltergeist && cd /opt/poltergeist
for file in compose.yaml hub.toml .env.example; do
  curl -fsSLO "https://raw.githubusercontent.com/iliagrig/Poltergeist/main/deploy/examples/cloud-hub/$file"
done
mv .env.example .env && chmod 600 .env   # then fill in the keys
```

Set the home's time zone in `hub.toml`, then:

```sh
docker compose run --rm hub config check
docker compose up -d
docker compose logs -f   # "polter: nodes connect to ws://127.0.0.1:8765"
```

The hub takes `127.0.0.1:8765` on the server: on the host network, its port is the server's.

## Connect a node

On the node's computer, keep the tunnel open, then start the node as usual:

```sh
ssh -N -L 8765:127.0.0.1:8765 user@server
uv run polter-node
```

## Update or roll back

```sh
docker compose pull && docker compose up -d
```

To roll back, set `image:` in `compose.yaml` to an earlier `sha-…` tag from the [package](https://github.com/iliagrig/Poltergeist/pkgs/container/poltergeist-hub).

## When something's wrong

| Symptom | Do |
|---|---|
| The node says the hub is unreachable | Check the tunnel is open, then `docker compose ps` on the server |
| The hub restarts again and again | `docker compose logs`, then `docker compose run --rm hub config check` |
| You need more detail | Add `command: ["--verbose", "hub"]` to the service in `compose.yaml` |
