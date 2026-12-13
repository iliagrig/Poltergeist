# Voice

Polter hears a phrase and says the answer: speech to text, the same turn as chat, text to speech.

## Goal

```
$ uv run polter voice
Enter: talk, Enter again: done, Ctrl-D: quit
listening…        # Enter, "который час", Enter
> который час
Сейчас 14:05.     # printed and spoken
```

## Flow

```mermaid
sequenceDiagram
    actor U as User
    participant C as Voice console
    participant S as Speech to text
    participant A as Assistant
    participant T as Text to speech
    U->>C: Enter
    C->>S: mic audio, as it's recorded
    U->>C: Enter
    S-->>C: который час, ru
    C->>A: turn: text, actor, ru
    A-->>C: Сейчас 14:05., ru
    C->>T: text, ru
    T-->>C: audio, as it's synthesized
    C-->>U: speaker
```

Where the parts live:

```mermaid
flowchart LR
    K["keyboard, mic, speaker"] <--> C["voice console<br/>hub adapter"]
    C --> V["voice turn<br/>hub application"]
    V --> A[Assistant]
    V --> S["SpeechToText<br/>port in sdk"]
    V --> T["TextToSpeech<br/>port in sdk"]
    G["plugins/stt/gladia"] -. implements .-> S
    E["plugins/tts/elevenlabs"] -. implements .-> T
```

- The turn hears the phrase's language from STT and speaks the reply's, which is `hub.language` when the phrase's has no pack ([dialog](dialog.md#language-of-a-turn)).
- An empty transcript ends the turn without a reply.

## Latency

From the end of the phrase to the first sound, measured on a Mac over home Wi-Fi:

| Stage | Takes |
|---|---|
| End of the phrase | The user's Enter |
| Final text after the audio ends: Gladia | 0.17–0.24 s |
| Intents and reply | ~2 ms |
| First audio: ElevenLabs Flash v2.5 | 0.16–0.21 s; 0.3–0.8 s on a new connection |
| Speaker | Built-in: none to speak of; Bluetooth: +0.1–0.3 s |
| **Total** | **~0.4 s, Bluetooth ~0.6 s, of the 1 s budget** |

End to end through the plugins, from recorded phrases: text 0.18–0.27 s, first audio 0.36–0.55 s after the phrase.

- Opening a Gladia session takes 0.3–0.7 s. It overlaps the phrase: the plugin opens it at the first audio and buffers until connected.
- ElevenLabs reuses one connection, alive after 90 s idle; only the first reply pays for a new one.

## API

```python
@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None
    """One of the languages asked for; None if unsure."""


@runtime_checkable
class SpeechToText(Protocol):
    async def transcribe(self, audio: AsyncIterable[bytes], among: Collection[str]) -> Transcript:
        """`audio`: 16-bit mono PCM at 16 kHz, as it's recorded. Returns once it ends."""
        ...


@runtime_checkable
class TextToSpeech(Protocol):
    @property
    def sample_rate(self) -> int:
        """Of the audio `synthesize` yields: 16-bit mono PCM."""
        ...

    def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        """Audio of `text`, a chunk at a time as it's synthesized."""
        ...
```

A provider plugin, as for any port:

```python
class ElevenLabsConfig(BaseModel):
    api_key: SecretStr = secret("ELEVENLABS_API_KEY")
    voice: str = Field(default="JBFqnCBsd6RMkjVDRZzb", description="Voice ID")
    voices: dict[str, str] = Field(default={}, description="Voice ID per language")
    model: str = "eleven_flash_v2_5"


plugin = Plugin("elevenlabs", config=ElevenLabsConfig)


@plugin.provider
def speech(config: ElevenLabsConfig) -> TextToSpeech:
    return ElevenLabs(config)
```

```toml
[providers]                      # only when several are installed
speech_to_text = ["gladia"]
text_to_speech = ["elevenlabs"]

[plugins.elevenlabs]            # its own settings: voice IDs mean nothing to another provider
voice = "JBFqnCBsd6RMkjVDRZzb"  # for every language
voices = { ru = "…" }           # except these
```

Keys: `GLADIA_API_KEY` and `ELEVENLABS_API_KEY` in the environment or `.env`. Without one, its plugin is off:

```
$ uv run polter chat
polter: warning: gladia is off: set GLADIA_API_KEY in the environment or .env
>
$ uv run polter voice
polter: speech to text gladia is off: set GLADIA_API_KEY in the environment or .env
```

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| STT provider | Gladia · OpenAI · Deepgram · local Whisper | Gladia live, solaria-1: streams, tells `en` from `ru` per utterance, final text 0.2 s after the audio. A local model joins later as the offline fallback |
| TTS provider | ElevenLabs · Google Chirp 3 HD · Cartesia · Piper | ElevenLabs Flash v2.5: the most natural intonation in `en` and `ru` by ear, 0.16 s to first audio. Piper sounds flat, misreads Russian soft signs, and is GPL-3.0 |
| Port shape | Whole recording → text · audio stream → final text · audio stream → partial texts | Stream in, final text out: the text is ready 0.2 s after the audio. Partials matter only for barge-in |
| Audio format | Each provider's · fixed | STT takes 16-bit mono PCM at 16 kHz, what every STT and VAD model takes. TTS declares its `sample_rate`: 24 kHz sounds better than 16, and PCM needs no decoder |
| TTS unit | A text per call · a text stream | A text per call: the sentence splitter of [0005](../adr/0005-streaming-voice-pipeline.md) will feed it a sentence at a time. ElevenLabs' text stream waits for the LLM |
| TTS transport | HTTP stream · WebSocket | HTTP stream over one kept-alive connection: as fast once connected, simpler |
| Gladia session | One per phrase · one kept open | Per phrase: a kept-open session streams and bills silence |
| Where mic and speaker live | The node, over protocol · a hub adapter, like `chat` | A hub adapter: the node comes with the Raspberry Pi. sounddevice (MIT) loads only for `polter voice`, so a hub without PortAudio still chats |
| End of the phrase | Enter · local VAD · the STT's endpointing | Enter, for now. VAD on the node, as [0005](../adr/0005-streaming-voice-pipeline.md) says, comes next; Enter still ends early |
| Reply language for TTS | The phrase's · the reply's | The reply's: `Assistant.answer` returns the text and its language |
| Voice settings | The hub's, for every provider · each provider's own | Each provider's, in its `[plugins.<name>]`: voice IDs, models and styles don't map across providers. The hub passes only the language |
| A plugin's key is missing | Stop every start · the plugin is off, with a warning | Off, with a warning: Polter starts with what it has, and CI has no keys. A `polter` command that needs the plugin stops and names the key; `enabled = false` silences the warning. Refines the [config](config.md#decisions) rule for missing settings |
| Fallback chains | Now · with a second provider | With a second provider: one per port until then |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | The packs' languages: STT chooses among them, TTS gets the reply's as `language_code`. Times as digits come out right in `en` and `ru` |
| Time: zones, daylight saving | Doesn't apply |
| Errors: what the user hears, what the logs get | A missing key: a warning, or a stop if `polter voice` needs it, as [above](#api). STT or TTS fails: the console prints `polter: speech to text failed: …`, the debug log gets the traceback, the next Enter tries again. A mic that sends only silence, as macOS does without permission: the console says where to allow it |
| Offline: what works without internet | Text chat only: both providers are cloud. Local ones join as fallbacks later |
| Users: who asked, what they may do | Unchanged: the console's actor, as in `chat` |
| Security: untrusted input, secrets | Keys only from the environment. Audio goes to Gladia, reply text to ElevenLabs; Gladia's free plan trains on audio unless opted out in its settings. A transcript is untrusted, like typed text |
| Latency: how long, against which budget | [Latency](#latency): ~0.4 s of 1 s |
| Config: what is configurable | `[providers] speech_to_text, text_to_speech`; `voice`, `voices` and `model` in `[plugins.elevenlabs]`, `model` in `[plugins.gladia]` |
| Tests: how we check it, evals included | The voice turn on fake STT, TTS, mic and speaker. Plugins against a fake ElevenLabs over httpx's mock transport and a fake Gladia WebSocket server. The console by hand: CI has no mic and no keys |
| Plugin authors: what they have to write | STT: `transcribe`. TTS: `sample_rate` and `synthesize`. One factory each, the port as return annotation |

## Out of scope

- VAD ending the phrase on silence: next.
- `evals/stt` on FLEURS clips, with latency per stage: next.
- Wake word, nodes, audio over protocol: with the Raspberry Pi.
- Barge-in, filler phrases, acting on partials: need echo cancellation.
- Streaming LLM sentences into TTS: with the agent.
- Listing a provider's voices from `polter`: its website lists them.
- Caching spoken phrases: when credits run short.
- Local providers and fallback chains: with a second provider per port.
