# Poltergeist

Self-hosted voice assistant platform. Say "Polter" and ask for a timer, the weather, music or the lights.

**Status:** early development. Polter answers typed phrases, and spoken ones through a node; hub and node run on one computer for now.

```mermaid
flowchart LR
    subgraph Home
        N1["Node · living room<br/>mic, speaker, Tuya"]
        N2["Node · kitchen"]
    end
    N1 <-->|WebSocket| H["Hub<br/>dialog, skills, state"]
    N2 <-->|WebSocket| H
```

Speech, AI, skills and devices are plugins. Run everything on one box or put the hub in the cloud.

## Develop

```sh
uv sync
uv run polter hub           # nodes connect to ws://127.0.0.1:8765; needs GLADIA_API_KEY and ELEVENLABS_API_KEY in .env
uv run polter-node          # in a second terminal: Enter, then speak
uv run polter chat          # try "what's the time now" or "который час"; the first run downloads a 270 MB model
uv run polter voice         # Enter, then speak; needs GLADIA_API_KEY and ELEVENLABS_API_KEY in .env
uv run polter config check  # checks ~/.config/poltergeist/hub.toml
uv run poe check            # everything CI runs
uv run poe evals-stt        # speech evals on FLEURS; needs GLADIA_API_KEY
```

## Docs

- [Architecture overview](docs/architecture/overview.md)
- [Repository layout](docs/architecture/repository.md)
- [Architecture decisions](docs/adr/README.md)
- [Write a plugin](docs/guides/write-a-plugin.md)

## License

[AGPL-3.0](LICENSE), except the plugin contracts `sdk` and `protocol`: [Apache-2.0](packages/sdk/LICENSE). [Why](docs/adr/0011-agpl-platform-apache-contracts.md).
