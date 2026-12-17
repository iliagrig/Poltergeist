# 0016. Wake words baked and rated per word, on clean data

- **Status:** Proposed
- **Date:** 2026-12-16

## Context

- Users wake Felix by name, and a household may want its own name. No ready model knows ours.
- The models and features openWakeWord ships are CC BY-NC-SA. Its package needs `tflite-runtime`, which has no wheel for Python 3.14 on Linux, so it can't install on a Pi.
- Whatever ships must allow commercial use and must not pass on share-alike terms ([0011](0011-agpl-platform-apache-contracts.md)).
- ElevenLabs forbids using its output to develop or improve any AI model, item 8 of its use policy. LiveKit's built-in data generation sends text to commercial TTS providers through LiveKit Inference. The Common Voice datasheet forbids imitating its speakers.
- livekit-wakeword's pretrained encoder adapts to a phrase without training. At one false alarm an hour, it catches «Феликс» in 88% of synthetic wakes, «Полтэр» in 69%. The word and how it's spelled for the encoder decide a lot: «Полтэр» spelled `polter` catches 3%.
- Training a word costs about two weeks of data pipeline, then a night of generation per word.
- A node runs on a Pi's CPU and listens all the time.
- Our real voices come from the household: personal data.

## Decision

| What | Rule |
|---|---|
| Model | livekit-wakeword v2, standard tier, baked for the word without training: one ONNX file, run by onnxruntime on the node. Its code and pretrained encoders are Apache-2.0 |
| Rating | A tool rates a word before it ships: the share of synthetic wakes caught at about one false alarm an hour. The default word is «Феликс» |
| Training | Later, for a word whose rating or live misses call for it. It fine-tunes the same model, so the node doesn't change |
| Tool | `training/wakeword`, Apache-2.0, on livekit-wakeword with its version pinned. The models it makes are Apache-2.0 too |
| Voices | Open TTS models that allow commercial use. No commercial TTS output, no cloned voices of corpus speakers |
| Every other dataset | Allows commercial use, with no share-alike. A manifest names each one's license and URL; a run that uses a source missing from it fails |
| Live recordings | Of consenting household members. They never enter git or a published dataset. A model trained on them ships only with everyone's consent |
| What leaves the node | Nothing until the word is detected. Then audio from the word's start, minus 0.3 s. After an answer, also a follow-up ([0017](0017-conversations-memory-per-node-and-follow-ups.md)) |
| Who decides | The node detects. Below a score no negative reached, the hub also checks that the transcript names the word ([how](../architecture/wakeword.md#two-stages)) |

We accept one risk: LiveKit hasn't said what data pretrained its encoders. They are licensed under Apache-2.0, but we can't audit everything they learned from. If that becomes a problem, we train from scratch on microWakeWord's architecture with clean data.

## Consequences

- **Gain:** any word works in minutes, with a number that says how well. A household picks a word that rates well instead of training one.
- **Gain:** the node needs only onnxruntime and numpy, which have wheels for Python 3.14 on Mac and Pi.
- **Gain:** few of the node's false alarms reach the user. The hub drops a doubtful wake whose transcript doesn't name the word, and checking costs nothing: it makes that transcript anyway.
- **Cost:** an untrained model doesn't learn the household's voices or a word's confusables. A word stands or falls on the encoder until training comes.
- **Cost:** the rating comes from synthetic voices. Real misses stay unknown until live recordings.
- **Cost:** our wrapper replaces livekit-wakeword's calibration sources. Every upgrade checks them again.
- **Cost:** a false wake sends a few seconds of the room to the cloud STT.

## Alternatives

| Option | Why not |
|---|---|
| Train a model per word from the start | Two weeks of pipeline before the first wake, a night of generation per word, and a word like «Полтэр» still starts weak |
| openWakeWord's pretrained features with our head | CC BY-NC-SA, and no `tflite-runtime` for Python 3.14 on a Pi |
| microWakeWord, trained from scratch | No encoder to start from: every word needs training and more data. It stays the fallback if the encoder's data turns out to matter |
| Picovoice Porcupine | Proprietary: a key per device and commercial plans |
| Voices from ElevenLabs or LiveKit Inference | Their terms forbid it |
| Voices cloned from Common Voice speakers | Its datasheet forbids imitating them |
| No local model: the hub's STT hears everything | Streams the home to the cloud all day, and pays for every minute |
| The node alone decides | Every false alarm on the node becomes Felix answering: about one an hour |
