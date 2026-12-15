# 0014. Roles ship as container images

- **Status:** Accepted
- **Date:** 2026-12-14

## Context

- Users run Polter on whatever they have: a Linux server, a VPS, a Raspberry Pi; amd64 or arm64.
- The hub needs Python 3.14 and native wheels: onnxruntime, lingua, tokenizers. Few distributions ship 3.14 yet.
- A home server often runs other services, which a role mustn't disturb.
- In-process plugins are Python packages found through entry points ([0007](0007-plugins-in-any-language.md)): whatever is installed next to the role.

## Decision

- Each role ships as an OCI image for amd64 and arm64: `ghcr.io/iliagrig/poltergeist-hub`, and `-node` with the Pi.
- CI builds each architecture on a native runner, tests the image, and publishes it from `main`.
- An image holds its role, the built-in plugins it runs and their models: it starts without downloads.
- Config and keys come from the host. The container writes only its state, to a volume.
- A Python plugin from outside the repo goes into a derived image: `FROM` ours, plus the plugin in its venv.
- A plugin in another process needs nothing from the image ([0007](0007-plugins-in-any-language.md)).
- Development stays on uv: `uv sync`, `uv run polter`.

## Consequences

- **Gain:** one command on any Linux with Docker or Podman, running exactly what CI tested.
- **Gain:** an update is a pull, and a rollback is the previous tag.
- **Gain:** the role can't touch the host beyond its config, keys, state and port.
- **Cost:** the hub's image takes 1.1 GB, half of it models, and 0.5 GB to pull. An update pulls only the layers that changed.
- **Cost:** a third-party Python plugin means building a derived image. Plugins in other processes avoid it.
- **Cost:** CI builds and tests every image twice, once per architecture.

## Alternatives

| Option | Why not |
|---|---|
| A clone, uv and a systemd unit | Every host repeats the setup, and its distribution decides the Python. Tied to systemd |
| A PyPI package and pipx | Python 3.14 and the native wheels are still the user's problem, with no restarts or sandbox |
| Debian packages, snap, Nix | Each reaches only its own users |
