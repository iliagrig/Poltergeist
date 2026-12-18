# Felix Home

Self-hosted voice assistant platform. Say "Felix" and ask for a timer, the weather, music or the lights.

**Status:** early development. Felix tells the time here or in a city and the date, counts days to a date, calculates, tells the weather, and sets, checks and cancels timers and alarms, typed or spoken through a node. The hub runs beside the node or in Docker on a server, amd64 or arm64.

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
uv run felix hub           # nodes connect to ws://127.0.0.1:8765; needs GLADIA_API_KEY and ELEVENLABS_API_KEY in .env
uv run felix-node          # in a second terminal: say «Феликс» or press Enter, then speak
uv run felix chat          # try "который час" or "таймер на 5 минут"; the first run downloads a 270 MB model
                           # with ANTHROPIC_API_KEY in .env, the agent answers the rest: "кто написал «Войну и мир»"
uv run felix config check  # checks ~/.config/felix/hub.toml
uv run poe check            # everything CI runs
uv run poe evals-stt        # speech evals on FLEURS; needs GLADIA_API_KEY
uv run poe evals-agent      # agent evals on the installed skills; needs ANTHROPIC_API_KEY
```

## Docs

- [Architecture overview](docs/architecture/overview.md)
- [Repository layout](docs/architecture/repository.md)
- [Architecture decisions](docs/adr/README.md)
- [Run the hub on a server](docs/guides/cloud-hub.md)
- [Write a plugin](docs/guides/write-a-plugin.md)

## License

[AGPL-3.0](LICENSE), except the plugin contracts `sdk` and `protocol`: [Apache-2.0](packages/sdk/LICENSE). [Why](docs/adr/0011-agpl-platform-apache-contracts.md).

Weather data by [Open-Meteo.com](https://open-meteo.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
