# Wake word

A node hears «Феликс» and starts a turn, the same turn Enter starts. Any word works without training: a tool rates how well the detector catches it, then bakes its model in minutes ([0016](../adr/0016-wake-words-baked-and-rated-per-word.md)).

## Goal

```
$ uv run felix-node
felix-node: connected to ws://127.0.0.1:8765 as mac
Say "Феликс" or press Enter: talk, a pause: done, Ctrl-D: quit
woke: 0.91           # "Феликс, который час"; the answer plays
turn 3: first audio in 0.58 s
woke: 0.64           # "…Феникс…"; nothing plays
```

```
$ uv run felix hub
mac > который час
mac < Сейчас 14:05.
mac: woke at 0.64, but nobody named Felix: dropped
```

```
$ cd training/wakeword
$ uv run felix-wakeword rate Ф+еликс П+олтэр      # + marks the stress
Феликс     as feliks     catches 88% at 1 false alarm an hour: works; the hub's check carries more
Полтэр     as полтэр     catches 69% at 1 false alarm an hour: poor, pick another word
$ uv run felix-wakeword bake Ф+еликс --name felix --spelling felix
felix.onnx, felix.json: catches 88%, sure above 0.59
```

## Two stages

The node fires generously; when it's unsure, the hub confirms the word in the transcript.

```mermaid
sequenceDiagram
    actor U as User
    participant N as Node
    participant H as Hub
    U->>N: "Феликс, который час"
    Note over N: detected at 0.64: below sure
    N->>H: phrase_start 3, wake: sure false
    N->>H: audio from the word's start, then live
    N->>H: phrase_end 3
    Note over H: STT: "Феликс, который час"
    alt names the word in its first three words
        Note over H: answers "который час"
        H->>N: speak 3, audio, turn_end 3
    else doesn't
        H->>N: turn_end 3, no speak
    end
```

| Score | Node | Hub |
|---|---|---|
| Below `threshold` | Nothing: the audio stays in memory | Nothing |
| `threshold` to `sure` | Starts a turn, `sure: false` | Answers only if the transcript names the word |
| Above `sure` | Starts a turn, `sure: true` | Answers: STT misspelling the name doesn't matter |

- `threshold`: the score that gives about one false alarm an hour on the calibration negatives.
- `sure`: the lowest score no negative reached. A word that some negative scores high gets a higher `sure`; one where no gap exists has none, and the hub checks every wake.
- The hub strips the name and any words before it. «Феликс, который час» reaches the assistant as «который час».
- The hub matches the word's spellings: «феликс», «felix». Edit distance would let in «Феникс».
- A dropped wake logs at INFO without its words; the transcript goes to debug.

## What leaves the node

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Listening
    Listening --> Turn: the word, or Enter
    Turn --> Listening: turn_end, the model starts fresh
```

- **Listening:** the mic stays open. The last 2 s of audio stay in memory; nothing is written or sent.
- **On the word:** the node sends from `pre_roll` before the detection, then live audio until the pause. `pre_roll` reaches 0.3 s before the word's start: the 95th percentile of start-to-detection in the rating's clips, plus 0.3 s, about 1 s.
- **The pause** counts from speech after the detection. «Феликс… который час» with a breath works; 5 s of silence ends the phrase, as after Enter.
- **During a turn** the detector is off: without echo cancellation, Felix would hear itself.
- **No sound on a wake** in this version: without echo cancellation, a beep lands in the command. The Mac prints `woke`; a Pi lights an LED, with the Pi node.

## Rating and baking a word

```mermaid
flowchart LR
    W["a word: Ф+еликс"] --> S["Silero: 29 voices, alone and before a command"]
    W --> B["LiveKit's encoder, baked for each spelling"]
    N["speech and noise: clean pools"] --> C["calibrate: 0.5 = one false alarm an hour"]
    B --> C
    S --> R["rating: share caught at 0.5"]
    C --> R
    C --> M["felix.onnx, felix.json"]
```

- **Bake:** livekit-wakeword's phrase encoder turns the word into scales and shifts, folded into the detector's weights. No training: a spelling takes about 20 s on the Mac's GPU, most of it calibration.
- **Spelling:** the phrase encoder reads any text, but each spelling rates differently. The tool bakes the word as written and its transliterations, up to 8 in all, and keeps the best. Spelling matters: «Полтэр» catches 69% as written, 3% as `polter`; «Феликс» 88% as `feliks`, 50% as written.
- **Calibrate:** livekit-wakeword's method on our pools: 2 h of speech and 40 min of noise alone, through simulated rooms, noise and codecs. The result folds into the head, so 0.5 gives about one false alarm an hour.
- **Rate:** Silero `v5_cis_base` says the word in its 29 Russian voices, alone and before a command. `+` marks the stress, «Ф+еликс»; without it Silero guesses. The rating is the share of those 58 clips scoring 0.5 or more.

| Rating | Means |
|---|---|
| 90% and up | Good |
| 70–90% | Works; the hub's check carries more |
| Below 70% | Pick another word, or train it |

The bands are a start: they move once live recordings show how synthetic ratings compare.

```json
{"word": "Феликс", "baked": "feliks", "rating": 0.88, "threshold": 0.5, "sure": 0.59, "pre_roll": 1.18, "spellings": ["феликс", "feliks", "felix"]}
```

- `spellings`: the word lowercased, the baked spelling if it's Latin, and any given with `--spelling`. System evals show what STT really writes.
- `bake` takes `--as felix` to skip the search, `--name` and `--out` for the files.
- The tool runs where torch does: the Mac, or any machine with torch. The hub doesn't run it in this version.
- The first run downloads about 750 MB, once, into `~/.cache/felix/wakeword` and Hugging Face's cache.
- The plugin ships the default word's model, baked by this tool.

## Data

| Data | Sources | Use |
|---|---|---|
| Rating voices | Silero `v5_cis_base`, MIT: 29 Russian voices | Rating, `pre_roll` |
| Eval voices | Qwen3-TTS 1.7B VoiceDesign, VoxCPM2: designed voices, also played through a speaker in a room | Evals: other models than the rating's, so they don't share its quirks |
| Confusables | The eval voices: «Феникс», «Алекс», «Филипп», «рефлекс», «эффект», … | Evals |
| Live | The household at 0.5, 2 and 4 m: the word and its confusables. Private | Evals, later training |
| Speech | Calibration: FLEURS ru and en, Common Voice 17 ru. Evals add LibriSpeech, Russian LibriSpeech, SOVA RuDevices, M-AILABS | Calibration, evals |
| Noise, music | Calibration: MUSAN noise, public domain and CC BY. Evals add FSD50K and FMA: only their CC0, public-domain and CC BY files | Calibration, evals |
| Rooms | Calibration: 300 rooms simulated with pyroomacoustics. Evals add BUT ReverbDB, ACE | Calibration, evals |

- `sources.toml` names each dataset and model with its license, URL and use. A run that uses a source missing from it fails.
- Left out: ElevenLabs and LiveKit Inference, whose terms forbid it; Piper, a GPL engine with two Russian voices; Golos, CHiME, DEMAND, share-alike; OpenSTT, ESC-50, WHAM!, non-commercial; AudioSet, MIT's room survey and DNS noise, unclear licenses. livekit-wakeword calibrates on the last two by default: the tool brings its own pools.
- Live recordings live in `~/.local/share/felix/recordings`, outside the repo.

## Training, later

When a word rates poorly or live misses beat the targets, training fine-tunes the same model: the node and the hub don't change.

- livekit-wakeword's trainer fine-tunes the top two encoder blocks and the head, from the baked model.
- Positives from designed TTS voices and household recordings; confusables and each round's false alarms as negatives.
- A round: ~45 min on the Mac's GPU, 6–8 h on the server's 4 CPU cores.
- Designed in this doc when a word needs it.

## Evals

```
$ uv run poe evals-wakeword      # needs eval data, ~10 GB; the system row needs GLADIA_API_KEY
wakeword felix: 412 positives, misses 4.1% at 0.50; 61 h of negatives, 1.2 false alarms an hour; sure above 0.93
wakeword felix + gladia: misses 5.8%, 0.04 false alarms an hour; spellings: феликс 391, felix 17
```

| Measure | On | Target |
|---|---|---|
| Node misses at `threshold` | 200+ live positives. Until those exist, the eval voices, also through a speaker | ≤ 3–5% |
| Node false alarms | 60+ h: Russian and English speech, TV, music, kitchen noise | ≤ 1–2 an hour |
| System misses: node, then the hub's check | The same positives through STT | ≤ 5–7% |
| System false alarms | The node's false alarms through STT | ≤ 0.05 an hour: about one a day |
| Word end to `phrase_start` | Positives | ≤ 0.3 s |
| End to end | «Феликс, …» before each phrase of `evals/intents`, in eval voices | As `evals/intents`: no wrong command |

- On demand, like `evals-stt`: CI has neither the data nor the keys.
- Negatives download once to `~/.cache/felix/evals/wakeword`; live positives come from the private folder.
- The evals write `threshold`, `sure` and the spellings they measure into `felix.json`.

## API

```python
@dataclass(frozen=True)
class WakeWord:
    spellings: tuple[str, ...]
    """How speech to text writes it, lowercased: the hub looks for one of these."""
    pre_roll: float
    """Seconds before a detection that reach back to 0.3 s before the word's start."""


@dataclass(frozen=True)
class Woke:
    score: float
    sure: bool
    """Above any negative: the hub needn't find the word in the transcript."""


@runtime_checkable
class WakeWordDetector(Protocol):
    @property
    def word(self) -> WakeWord: ...

    def listen(self) -> Callable[[bytes], Woke | None]:
        """A check for one audio stream: whether its next chunk completes the word.

        Chunks: audio at `SAMPLE_RATE`, any length. Runs in the event loop: keep it fast.
        """
        ...
```

```
node → hub  {"type": "phrase_start", "turn": 3, "wake": {"score": 0.64, "sure": false, "spellings": ["феликс", "felix"]}}
```

- `wake` is absent after Enter: the hub answers as now.
- The node sends the spellings, so the hub knows no model. Another word needs no change on the hub.

```toml
# node.toml
[plugins.livekit]
threshold = 0.5        # default: the model's .json
model = "felix"        # or the path to a model felix-wakeword baked
```

- `enabled = false` in `[plugins.livekit]` turns the wake word off: Enter only.
- The plugin, `plugins/wakeword/livekit`, ships `felix.onnx` and `felix.json`, Apache-2.0 like the tool that bakes them. A node works offline from install.

## Decisions

| Question | Options | Choice, and why |
|---|---|---|
| The word | «Полтэр» · «Феликс» · another name | «Феликс»: it rates 88%, «Полтэр» 69%, and few people around share it |
| Per word | Train each word · bake it untrained and rate it, train later | Bake and rate: a word works in minutes, and the rating steers people to words that work. Training waits for a word that needs it |
| Where the tool runs | On the hub · `training/wakeword`, on any machine with torch | `training/wakeword`: torch and Silero would add about 1 GB to the hub's image. The dashboard may run it on the hub later |
| Rating voices | Silero · Qwen3-TTS · VoxCPM2 | Silero `v5_cis_base`: MIT, 50× real time on a CPU, so a rating's 58 clips take seconds. Evals use the other two, so a word isn't judged by the voices it was rated on |
| Engine | livekit-wakeword v2 · openWakeWord · microWakeWord · Porcupine | livekit-wakeword v2: [0016](../adr/0016-wake-words-baked-and-rated-per-word.md) |
| What leaves the node | All audio · after the word · from the word's start | From 0.3 s before the word's start, only after a detection: the hub can check the word, and nothing said before it leaves |
| Who confirms | The node alone · the hub, always · the hub, when the node is unsure | The hub, when unsure: a sure wake doesn't depend on how STT spells a name, and a check costs nothing: the transcript is made anyway |
| How the hub matches | Edit distance · the word's spellings | Spellings: edit distance 1 takes «Феникс» for «Феликс» |
| Where spellings live | The hub's config · the model's `.json`, sent with each wake | The model's: one file describes the word, and the hub stays unaware of models |
| Sound on a wake | A beep · none | None until echo cancellation: a beep would land in the command |
| The tool's code | Another repo · this repo, AGPL · this repo, Apache-2.0, its own uv project | This repo, Apache-2.0, its own project: anyone may reuse it, and torch stays out of `uv sync` |
| livekit-wakeword's internals | Fork · a wrapper on a pinned version | A wrapper on `==2.2.0`: it reuses baking, augmentation and export, and calibrates by livekit-wakeword's method on our pools. A fork if an upgrade moves them |
| Tier | Standard · micro | Standard: a Pi runs ONNX. Micro is for an ESP32, later |
| Model in git | In the plugin · downloaded on first start | In the plugin: 7 MB, and no download at first start |

## Checklist

| Concern | Answer |
|---|---|
| Languages: what the user says and hears | «Феликс» in any language. STT may write it in Cyrillic or Latin: both match. Rating needs a word Silero's Russian voices can say |
| Time: zones, daylight saving | Doesn't apply |
| Errors: what the user hears, what the logs get | A missing or broken model: the node warns and keeps Enter, as without VAD. The detector fails: the node names it and keeps Enter. A dropped wake: one INFO line on the hub, without words |
| Offline: what works without internet | Detection: it runs on the node. The turn needs the hub, as before |
| Users: who asked, what they may do | Anyone in the room. Telling voices apart comes with users |
| Security: untrusted input, secrets | The mic is always open; the last 2 s stay in memory. Audio leaves only after a detection, from the word's start. At one false alarm an hour, ~25 snippets of a few seconds a day reach the cloud STT. Recordings: consent, outside the repo |
| Latency: how long, against which budget | The turn starts ≤ 0.3 s after the word; from then on, as with Enter. The detector's CPU on a Pi is measured with the Pi node: if it takes over 10 ms per 0.1 s chunk, it moves to a thread |
| Config: what is configurable | `node.toml`: `threshold`, `model`, `enabled` in `[plugins.livekit]`. Nothing on the hub |
| Tests: how we check it, evals included | The node on a fake detector: what it sends, from where, the pause after the word, Enter beside it. The hub's check and stripping on transcripts. The protocol's `wake`. The plugin: its model fires on a short clip of «Феликс» kept in the tests, not on «Феникс». The tool: rating and baking on a tiny untrained encoder; the model it writes streams in onnxruntime. Quality: [evals](#evals) |
| Plugin authors: what they have to write | A wake word plugin: `word` and `listen`, like VAD's `listen` |

## Out of scope

- Training a word: [later](#training-later).
- Rating or baking from the dashboard, on the hub.
- A sound on a wake, waking while Felix talks: need echo cancellation.
- Several words, or a word per user.
- Follow-up phrases without the name.
- Telling household voices apart.
- Words Silero's Russian voices can't say: need another rating voice.
- The micro tier for microcontrollers.
