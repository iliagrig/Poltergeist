# Voice

Felix hears a phrase and says the answer: speech to text, the same turn as chat, text to speech.

## Goal

A [node](node.md#goal) hears and speaks; the hub understands:

```
$ uv run felix-node
Say "Феликс" or press Enter: talk, a pause: done, Ctrl-D: quit
listening…        # Enter, "который час", a pause; "Сейчас 14:05." plays
```

## Flow

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node
    participant D as Voice activity detector
    participant V as Hub: voice turn
    participant S as Speech to text
    participant A as Assistant
    participant T as Text to speech
    U->>N: Enter
    loop every 0.1 s of mic audio
        N->>V: audio
        V->>S: audio
        N->>D: audio
        D-->>N: speech or not
    end
    Note over N: 0.5 s without speech: the phrase ends
    S-->>V: который час, ru
    V->>A: turn: text, actor, ru
    A-->>V: Сейчас 14:05., ru
    V->>T: text, ru
    T-->>V: audio, as it's synthesized
    V-->>N: audio
    N-->>U: speaker
```

Where the parts live:

```mermaid
flowchart LR
    K["keyboard, mic, speaker"] <--> C["console<br/>node adapter"]
    C --> L["listener: where a phrase ends<br/>node application"]
    C <-->|WebSocket| H["node server<br/>hub adapter"]
    H --> V["voice turn<br/>hub application"]
    V --> A[Assistant]
    L --> D["VoiceActivityDetector<br/>port in sdk"]
    V --> S["SpeechToText<br/>port in sdk"]
    V --> T["TextToSpeech<br/>port in sdk"]
    SI["plugins/vad/silero"] -. implements .-> D
    G["plugins/stt/gladia"] -. implements .-> S
    E["plugins/tts/elevenlabs"] -. implements .-> T
```

When the phrase ends:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Waiting: Enter
    Waiting --> Speaking: speech
    Speaking --> Pausing: no speech
    Pausing --> Speaking: speech
    Pausing --> [*]: 0.5 s
    Waiting --> [*]: 5 s, nothing heard
```

- Enter ends the phrase early. Any phrase ends at 15 s: noise that never pauses mustn't stream to the cloud forever.
- The turn's language is the text's, or STT's when the detector is unsure ([dialog](dialog.md#language-of-a-turn)). It speaks the reply's, which is `hub.language` when the turn's has no pack.
- An empty transcript ends the turn without a reply.

## Latency

From the last word to the first sound, measured on a Mac over home Wi-Fi:

| Stage | Takes |
|---|---|
| The pause that ends the phrase | 0.5 s |
| Silero noticing it | 0.05–0.2 s: the model's lag and the 0.1 s mic chunk |
| Final text after the audio ends: Gladia | 0.12–0.14 s median, at most 0.26 s in [evals](#evals) |
| Intents and reply | ~2 ms |
| First audio: ElevenLabs Flash v2.5 | 0.16–0.21 s; 0.3–0.8 s on a new connection |
| Speaker | Built-in: none to speak of; Bluetooth: +0.1–0.3 s |
| **Total** | **~1.0 s: the whole 1 s budget** |

Live, the whole turn on recorded phrases: text 0.76–0.91 s, first audio 0.95–1.08 s after the last word. A 0.3 s pause brings the text 0.2 s sooner.

Each turn logs its timings, counted from `phrase_end` on each side's own clock:

```
hub   mac: turn 1: text in 0.31 s, first sentence in 0.31 s, first audio in 0.52 s, round trip 41 ms
node  turn 1: first audio in 0.58 s
```

- The node's `first audio in` is what the user waits; minus the hub's, it's the link.
- `first sentence`: when the answer's first sentence was written; later than the text only for the [agent](agent.md#flow).
- Add the pause and Silero's lag, 0.55–0.7 s, for the time from the last word.
- `round trip`: the hub's last ping to the node, every 10 s; missing until the first.
- A turn that fails logs its error instead.

- Silero takes 0.07 ms per 32 ms window on a Mac: it runs in the event loop.
- Opening a Gladia session takes 0.3–0.7 s. It overlaps the phrase: the plugin opens it at the first audio and buffers until connected.
- ElevenLabs reuses one connection, alive after 90 s idle; only the first reply pays for a new one.

## Evals

`evals/stt` checks hearing on real speech: the first 20 test clips per language of [FLEURS](https://huggingface.co/datasets/google/fleurs), read sentences under CC-BY-4.0. They download once to `~/.cache/felix/evals/fleurs` and stay out of git.

```
$ uv run poe evals-stt     # ~2 min; needs GLADIA_API_KEY; ~7 min of Gladia audio
stt gladia en: 20 clips, WER 5.2%, language 20 right, 0 wrong, 0 unsure, text 0.12 s after the audio, at most 0.26
stt gladia ru: 20 clips, WER 6.4%, language 20 right, 0 wrong, 0 unsure, text 0.14 s after the audio, at most 0.23
vad silero en: phrases cut by a 0.3 / 0.5 / 0.8 s pause: 6 / 3 / 1 of 19; 1 over 15 s left out
vad silero ru: phrases cut by a 0.3 / 0.5 / 0.8 s pause: 7 / 2 / 0 of 15; 5 over 15 s left out
```

| Measure | How | Fails when |
|---|---|---|
| Words: WER per language | Word edit distance to FLEURS' transcription; both lowercased, without punctuation, ё as е | Over 10%: a broken provider or setting, as [naming `solaria-1`](#decisions) was. Digits against spelled-out numbers count as errors |
| Language | The turn's, as Felix picks it from the transcript, against the clip's | Any is wrong: Felix would answer in it |
| Latency: text after the audio ends | The last 2 s paced like a mic, the rest as fast as the provider takes it: the same latency as fully paced, in a fifth of the time | Never: the network varies |
| VAD: phrases cut short | `until_pause` at each pause; cut if speech follows its end. Clips over 15 s are left out: the limit would end them, not a pause | Never: read sentences pause more than commands do |

- Every installed STT provider whose key is set runs, as [0008](../adr/0008-providers-with-fallbacks.md) asks; now that's Gladia. Every installed VAD too.
- Not in `poe check` or CI: they need keys, cost provider minutes and download ~20 MB. The pytest marker `live` keeps them out; `poe evals-stt` runs only them.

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


@runtime_checkable
class VoiceActivityDetector(Protocol):
    def listen(self) -> Callable[[bytes], bool]:
        """A check for one audio stream: whether its next chunk holds speech.

        Chunks: 16-bit mono PCM at 16 kHz, any length. Runs in the event loop: keep it fast.
        """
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
# node.toml
[voice]
pause = 0.5                      # seconds without speech that end a phrase

[plugins.silero]
threshold = 0.5                  # speech probability that counts as speech
```

```toml
# hub.toml
[providers]                      # only when several are installed
speech_to_text = ["gladia"]
text_to_speech = ["elevenlabs"]

[plugins.elevenlabs]            # its own settings: voice IDs mean nothing to another provider
voice = "JBFqnCBsd6RMkjVDRZzb"  # for every language
voices = { ru = "…" }           # except these
```

Keys: `GLADIA_API_KEY` and `ELEVENLABS_API_KEY` in the environment or `.env`. Without one, its plugin is off:

```
$ uv run felix chat
felix: warning: gladia is off: set GLADIA_API_KEY in the environment or .env
>
$ uv run felix hub
felix: speech to text gladia is off: set GLADIA_API_KEY in the environment or .env
```

Without a voice activity detector, Enter ends the phrase:

```
$ uv run felix-node
felix-node: warning: no voice activity detector installed: install felix-vad-silero; Enter ends a phrase
felix-node: connected to ws://127.0.0.1:8765 as mac
Say "Феликс" or press Enter: talk, Enter again: done, Ctrl-D: quit
```

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| STT provider | Gladia · OpenAI · Deepgram · local Whisper | Gladia live: streams, chooses among the packs' languages, final text 0.13 s after the audio. A local model joins later as the offline fallback |
| Gladia model | `solaria-1`, the documented default · none named | None: naming `solaria-1` hears worse, WER 8% and 12–14% against 5% and 6–7% in `en` and `ru`, and ends 5–7 of 20 Russian clips with a made-up "Продолжение следует". `model` in `[plugins.gladia]` still names one |
| TTS provider | ElevenLabs · Google Chirp 3 HD · Cartesia · Piper | ElevenLabs Flash v2.5: the most natural intonation in `en` and `ru` by ear, 0.16 s to first audio. Piper sounds flat, misreads Russian soft signs, and is GPL-3.0 |
| Port shape | Whole recording → text · audio stream → final text · audio stream → partial texts | Stream in, final text out: the text is ready 0.2 s after the audio. Partials matter only for barge-in |
| Audio format | Each provider's · fixed | STT takes 16-bit mono PCM at 16 kHz, what every STT and VAD model takes. TTS declares its `sample_rate`: 24 kHz sounds better than 16, and PCM needs no decoder |
| TTS unit | A text per call · a text stream | A text per call: the sentence splitter of [0005](../adr/0005-streaming-voice-pipeline.md) will feed it a sentence at a time. ElevenLabs' text stream waits for the LLM |
| TTS transport | HTTP stream · WebSocket | HTTP stream over one kept-alive connection: as fast once connected, simpler |
| Gladia session | One per phrase · one kept open | Per phrase: a kept-open session streams and bills silence |
| Where mic and speaker live | The node, over protocol · a hub adapter, like `chat` | The [node](node.md), with VAD: a hub on a VPS has no mic. sounddevice (MIT) is the node's; the hub needs no PortAudio |
| End of the phrase | Enter · local VAD · the STT's endpointing | Local VAD where the mic is, on the node, as [0005](../adr/0005-streaming-voice-pipeline.md) says: it works with any STT. Gladia's endpointing has the text 0.4–0.5 s after the last word, but ties the end of a phrase to one provider. Enter still ends it early |
| VAD model | Silero v6 · WebRTC VAD · TEN VAD | Silero v6.2 through pysilero-vad (MIT): no dependencies, the model inside, wheels for Mac and Pi. The official silero-vad pulls in torch; WebRTC VAD is older and less accurate; TEN VAD's license forbids competing with Agora |
| VAD port shape | Speech probability per window · speech or not per chunk | Speech or not, per chunk of any length: the threshold is the provider's setting, the pause is the node's and the same for every provider. `listen` gives each phrase a fresh model state |
| The pause | 0.3 · 0.5 · 0.8 s | 0.5 s, the default of OpenAI's realtime API. 0.3 s answers 0.2 s sooner but ends a phrase at a breath; 0.8 s blows the budget. `[voice] pause` in `node.toml` changes it |
| When STT gets audio | From Enter · from the first speech | From Enter: the Gladia session opens while the user starts to talk. From the first speech, a short phrase would wait 0.3–0.7 s for it |
| No VAD installed or enabled | Stop · Enter only, with a warning | Enter only, with a warning: Felix starts with what it has, as with a missing key |
| Reply language for TTS | The phrase's · the reply's | The reply's: `Assistant.answer` returns the text and its language |
| Voice settings | The hub's, for every provider · each provider's own | Each provider's, in its `[plugins.<name>]`: voice IDs, models and styles don't map across providers. The hub passes only the language |
| A plugin's key is missing | Stop every start · the plugin is off, with a warning | Off, with a warning: Felix starts with what it has, and CI has no keys. A `felix` command that needs the plugin stops and names the key; `enabled = false` silences the warning. Refines the [config](config.md#decisions) rule for missing settings |
| Fallback chains | Now · with a second provider | With a second provider: one per port until then |
| Eval speech | Own recordings · Common Voice · FLEURS | FLEURS: `en`, `ru` and 100 more languages, ungated, a standard benchmark. Common Voice needs an account; own recordings come with the node. Its sentences are longer than commands, so VAD cut-offs are a worst case |
| Eval clips | Random · the first N of the test archive | The first 20 per language at a pinned revision: the same clips every run, and the download stops after them, ~10 MB instead of 290–430 MB |
| When `evals/stt` runs | `poe check` · on demand | On demand: CI has no keys, and each run costs ~7 min of provider audio |
| Turn timings | None · the hub's · both sides' | Both sides': the hub's show its stages, the node's what the user waits, and their difference is the link. Each on its own clock, so the two needn't agree on the time |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | The packs' languages: STT chooses among them, TTS gets the reply's as `language_code`. Times as digits come out right in `en` and `ru` |
| Time: zones, daylight saving | Doesn't apply |
| Errors: what the user hears, what the logs get | A missing key: a warning, or a stop if `felix hub` needs it, as [above](#api). STT or TTS fails: the hub's console names the stage, as in `mac: speech to text failed: …`, `--verbose` adds the traceback, the node says the hub couldn't answer. VAD fails: the node names it. The next Enter tries again. A mic that sends only silence, as macOS does without permission: the node says where to allow it |
| Offline: what works without internet | Text chat only: STT and TTS are cloud, only Silero is local. Local ones join as fallbacks later |
| Users: who asked, what they may do | The node is the actor: `Actor(node="mac")` |
| Security: untrusted input, secrets | Keys only from the environment. Audio goes to Gladia, reply text to ElevenLabs; Gladia's free plan trains on audio unless opted out in its settings. A transcript is untrusted, like typed text |
| Latency: how long, against which budget | [Latency](#latency): ~1.0 s of 1 s |
| Config: what is configurable | `node.toml`: `[voice] pause`, `[providers] voice_activity_detector`, `threshold` in `[plugins.silero]`. `hub.toml`: `[providers] speech_to_text, text_to_speech`, `voice`, `voices` and `model` in `[plugins.elevenlabs]`, `model` in `[plugins.gladia]` |
| Tests: how we check it, evals included | The voice turn on fake STT and TTS. Where a phrase ends on fake VAD and mic: each way. The node's console on a fake hub; hub and node together in [node](node.md#checklist). Silero on silence, noise, a tone and vowels synthesized in the test, so no audio files. Plugins against a fake ElevenLabs over httpx's mock transport and a fake Gladia WebSocket server. The console by hand: CI has no mic and no keys. [Evals](#evals) on FLEURS, on demand |
| Plugin authors: what they have to write | VAD: `listen`. STT: `transcribe`. TTS: `sample_rate` and `synthesize`. One factory each, the port as return annotation |

## Out of scope

- TTS evals: with a second TTS provider to compare.
- Wake word: [its own doc](wakeword.md).
- Answering before the pause ends, on a turn-end model or the STT's finals: after `evals/stt` counts cut-off phrases.
- Checking a phrase's speaking rate against made-up text: once an STT makes text up again. The made-up "Продолжение следует" ran at 99–687 characters a second, speech at 15–24, but one real short utterance at 52; confidence and VAD didn't tell them apart. `evals/stt` shows a return in WER.
- Barge-in, filler phrases, acting on partials: need echo cancellation.
- Listing a provider's voices from `felix`: its website lists them.
- Caching spoken phrases: when credits run short.
- Local providers and fallback chains: with a second provider per port.
