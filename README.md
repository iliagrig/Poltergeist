<p align="center">
  <img src="docs/assets/banner.svg" alt="Felix Home: a self-hosted voice assistant" width="880">
</p>

<p align="center">
  <a href="https://github.com/iliagrig/felix-home/actions/workflows/ci.yml"><img src="https://github.com/iliagrig/felix-home/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-blue" alt="License: AGPL-3.0"></a>
  <img src="https://img.shields.io/badge/python-3.14-3776ab?logo=python&logoColor=white" alt="Python 3.14">
  <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json" alt="uv"></a>
  <img src="https://img.shields.io/badge/status-early%20development-orange" alt="Status: early development">
</p>

Say "Felix" in a room and ask for the time, a timer or the weather. Nodes in rooms hear and speak, one hub understands and acts, everything else is a plugin.

## Talk to it

Real answers from `felix chat`. Felix replies in the language you speak.

| You say | Felix answers |
|---|---|
| What time is it in Tokyo? | It's 1:45 AM in Tokyo. |
| Set a timer for ten minutes | Timer set for 10 minutes. |
| How much time is left? | 10 minutes left. |
| What's 15 percent of 2400? | 15% of 2,400 is 360. |
| Wake me up tomorrow at 7 am | Alarm set for tomorrow at 7:00 AM. |
| Какая погода в Вене? | Вена: сейчас 10 °C, пасмурно, вероятность осадков 13%. |
| Сколько дней до Нового года? | До 1 января 14 дней. |
| Кто написал «Войну и мир»? | «Войну и мир» написал Лев Толстой. |

## How it works

| ![Felix dozing](docs/assets/felix-sleep.svg) | ![Felix listening](docs/assets/felix-listen.svg) | ![Felix thinking](docs/assets/felix-think.svg) | ![Felix speaking](docs/assets/felix-speak.svg) |
|:-:|:-:|:-:|:-:|
| Waits for "Felix" | Listens: speech → text | Thinks: a skill or the agent | Answers: text → speech |

```mermaid
flowchart LR
    subgraph Node["Node · in a room"]
        W["Wake word<br/>«Феликс»"]
        S[Speaker]
    end
    subgraph Hub
        STT["Speech → text"] --> I{Intents}
        I -->|sure| K[Skills]
        I -->|not sure| A[LLM agent]
        A --> K
        K --> R[Reply]
        A --> R
        R --> TTS["Text → speech"]
    end
    W -->|audio| STT
    TTS -->|audio| S
```

- Frequent phrases go straight to a skill, matched by meaning; the agent handles the rest and calls the same skills.
- Every stage streams, so Felix starts speaking before the answer is complete.
- Skills return data, never words: the hub says it in your language, so a new language is added once for all skills.
- Hub and node run on one laptop, or the hub goes to a server: [where it runs](docs/architecture/overview.md#where-it-runs).

## Plugins

Each row is a plugin and can be swapped: [write one](docs/guides/write-a-plugin.md).

| Does | Plugin | Runs on |
|---|---|---|
| Wake word | Our own «Феликс» model on [livekit-wakeword](plugins/wakeword/livekit) | Node |
| Voice activity | [Silero VAD](plugins/vad/silero) | Node |
| Speech to text | [Gladia](plugins/stt/gladia) | Cloud |
| Language | [Lingua](plugins/langid/lingua) | Hub |
| Intents | Multilingual embeddings on [fastembed](plugins/embedding/fastembed) | Hub |
| Agent | [Claude](plugins/llm/anthropic) Haiku 5.5 | Cloud |
| Text to speech | [ElevenLabs](plugins/tts/elevenlabs) | Cloud |
| Skills | [Clock](plugins/skill/clock), [timers](plugins/skill/timers), [alarms](plugins/skill/alarms), [weather](plugins/skill/weather), [calculator](plugins/skill/calculator) | Hub |

## Roadmap

- [x] Hub and nodes over WebSocket; the hub in Docker for amd64 and arm64
- [x] Our own wake word «Феликс», [trained in this repo](training/wakeword)
- [x] Skills: time and dates, timers, alarms, weather, calculator
- [x] LLM agent for everything else, with follow-ups without the wake word
- [ ] Node on a Raspberry Pi with a speakerphone
- [ ] Devices: lights and plugs
- [ ] Music
- [ ] Local providers, to run offline

## Try it

Needs [uv](https://docs.astral.sh/uv/). Keys go in `.env`: `GLADIA_API_KEY` and `ELEVENLABS_API_KEY` for voice, `ANTHROPIC_API_KEY` for the agent.

```sh
uv sync
uv run felix chat          # type "what time is it"; the first run downloads a 270 MB model
uv run felix hub           # nodes connect to ws://127.0.0.1:8765
uv run felix-node          # in a second terminal: say "Felix" or press Enter, then speak
```

On a server: [run the hub in Docker](docs/guides/cloud-hub.md).

## Develop

```sh
uv run felix config check  # checks ~/.config/felix/hub.toml
uv run poe check           # everything CI runs
uv run poe evals-stt       # speech evals on FLEURS; needs GLADIA_API_KEY
uv run poe evals-agent     # agent evals on the installed skills; needs ANTHROPIC_API_KEY
```

Docs: [architecture](docs/architecture/overview.md), [repository layout](docs/architecture/repository.md), [decisions](docs/adr/README.md).

## License

[AGPL-3.0](LICENSE), except the plugin contracts `sdk` and `protocol`: [Apache-2.0](packages/sdk/LICENSE). [Why](docs/adr/0011-agpl-platform-apache-contracts.md).

Weather data by [Open-Meteo.com](https://open-meteo.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
