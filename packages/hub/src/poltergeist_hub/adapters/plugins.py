"""The provider the hub takes for each port it uses. See docs/adr/0008."""

from collections.abc import Sequence

from poltergeist_runtime.config import Config
from poltergeist_runtime.plugins import (
    Chosen,
    StartupError,
    choose_provider,
    create,
    require_provider,
)
from poltergeist_sdk import (
    Embedder,
    LanguageDetector,
    Plugin,
    SpeechToText,
    TextToSpeech,
    VoiceActivityDetector,
)


def choose_embedder(plugins: Sequence[Plugin], config: Config) -> Chosen:
    """Intents need an embedder: none is an error."""
    return require_provider(plugins, config, Embedder, "poltergeist-embedding-fastembed")


def start_embedder(plugins: Sequence[Plugin], config: Config) -> Embedder:
    """The chosen embedder, created with its plugin's settings."""
    chosen = choose_embedder(plugins, config)
    if isinstance(embedder := create(chosen, config), Embedder):
        return embedder
    raise StartupError(f"embedder {chosen[0]} doesn't implement Embedder")


def start_language_detector(plugins: Sequence[Plugin], config: Config) -> LanguageDetector | None:
    """The chosen detector; without one, a turn is in the language STT heard, or `hub.language`."""
    if (chosen := choose_provider(plugins, config, LanguageDetector)) is None:
        return None
    if isinstance(detector := create(chosen, config), LanguageDetector):
        return detector
    raise StartupError(f"language detector {chosen[0]} doesn't implement LanguageDetector")


def start_speech_to_text(plugins: Sequence[Plugin], config: Config) -> SpeechToText:
    """Voice can't run without it."""
    chosen = require_provider(plugins, config, SpeechToText, "poltergeist-stt-gladia")
    if isinstance(stt := create(chosen, config), SpeechToText):
        return stt
    raise StartupError(f"speech to text {chosen[0]} doesn't implement SpeechToText")


def start_text_to_speech(plugins: Sequence[Plugin], config: Config) -> TextToSpeech:
    """Voice can't run without it."""
    chosen = require_provider(plugins, config, TextToSpeech, "poltergeist-tts-elevenlabs")
    if isinstance(tts := create(chosen, config), TextToSpeech):
        return tts
    raise StartupError(f"text to speech {chosen[0]} doesn't implement TextToSpeech")


def start_voice_activity_detector(
    plugins: Sequence[Plugin], config: Config
) -> VoiceActivityDetector:
    """Voice runs without it, ending each phrase on Enter: the caller warns why."""
    chosen = require_provider(plugins, config, VoiceActivityDetector, "poltergeist-vad-silero")
    if isinstance(vad := create(chosen, config), VoiceActivityDetector):
        return vad
    raise StartupError(
        f"voice activity detector {chosen[0]} doesn't implement VoiceActivityDetector"
    )
