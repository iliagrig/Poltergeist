from collections.abc import Iterable, Sequence
from typing import Protocol

from poltergeist_hub.application.config import Config, port_key
from poltergeist_sdk import (
    Embedder,
    LanguageDetector,
    Plugin,
    SpeechToText,
    TextToSpeech,
    VoiceActivityDetector,
)
from poltergeist_sdk.providers import Provider

ENTRY_POINT_GROUP = "poltergeist.plugins"

type Chosen = tuple[str, Provider]
"""A plugin's name and its provider."""


class StartupError(Exception):
    """The hub can't start; the message says why and what to do."""


class EntryPoint(Protocol):
    @property
    def name(self) -> str: ...

    def load(self) -> object: ...


def load_plugins(entries: Iterable[EntryPoint]) -> list[Plugin]:
    """Loads one plugin per entry point; the entry point's name must be the plugin's name."""
    plugins = []
    for entry in entries:
        plugin = entry.load()
        if not isinstance(plugin, Plugin):
            raise TypeError(f"entry point {entry.name!r} must name a Plugin, not {plugin!r}")
        if plugin.name != entry.name:
            raise ValueError(f"entry point {entry.name!r} loads plugin {plugin.name!r}")
        plugins.append(plugin)
    return sorted(plugins, key=lambda plugin: plugin.name)


def choose_provider(plugins: Sequence[Plugin], config: Config, port: type) -> Chosen | None:
    """The first in `[providers]` that's on, else the only one on; None if none is."""
    offers = {
        p.name: provider
        for p in plugins
        if p.name in config.plugins and (provider := p.providers.get(port))
    }
    key = port_key(port)
    if order := config.providers.get(key):
        return next(((name, offers[name]) for name in order if name in offers), None)
    if len(offers) > 1:
        names = ", ".join(offers)
        raise StartupError(
            f"several {_noun(port)}s enabled ({names}): pick one in [providers] {key}"
        )
    return next(iter(offers.items()), None)


def require_provider(plugins: Sequence[Plugin], config: Config, port: type, install: str) -> Chosen:
    """For what can't run without the port: none says why, and what to do."""
    if chosen := choose_provider(plugins, config, port):
        return chosen
    noun = _noun(port)
    offering = [p.name for p in plugins if port in p.providers]
    for name in offering:
        if reason := config.off.get(name):
            raise StartupError(f"{noun} {name} is off: {reason}")
    if offering:
        raise StartupError(f"no {noun} enabled: enable {', '.join(offering)}")
    raise StartupError(f"no {noun} installed: install {install}")


def choose_embedder(plugins: Sequence[Plugin], config: Config) -> Chosen:
    """Intents need an embedder: none is an error."""
    return require_provider(plugins, config, Embedder, "poltergeist-embedding-fastembed")


def start_embedder(plugins: Sequence[Plugin], config: Config) -> Embedder:
    """The chosen embedder, created with its plugin's settings."""
    chosen = choose_embedder(plugins, config)
    if isinstance(embedder := _create(chosen, config), Embedder):
        return embedder
    raise StartupError(f"embedder {chosen[0]} doesn't implement Embedder")


def start_language_detector(plugins: Sequence[Plugin], config: Config) -> LanguageDetector | None:
    """The chosen detector; without one, a turn is in the language STT heard, or `hub.language`."""
    if (chosen := choose_provider(plugins, config, LanguageDetector)) is None:
        return None
    if isinstance(detector := _create(chosen, config), LanguageDetector):
        return detector
    raise StartupError(f"language detector {chosen[0]} doesn't implement LanguageDetector")


def start_speech_to_text(plugins: Sequence[Plugin], config: Config) -> SpeechToText:
    """Voice can't run without it."""
    chosen = require_provider(plugins, config, SpeechToText, "poltergeist-stt-gladia")
    if isinstance(stt := _create(chosen, config), SpeechToText):
        return stt
    raise StartupError(f"speech to text {chosen[0]} doesn't implement SpeechToText")


def start_text_to_speech(plugins: Sequence[Plugin], config: Config) -> TextToSpeech:
    """Voice can't run without it."""
    chosen = require_provider(plugins, config, TextToSpeech, "poltergeist-tts-elevenlabs")
    if isinstance(tts := _create(chosen, config), TextToSpeech):
        return tts
    raise StartupError(f"text to speech {chosen[0]} doesn't implement TextToSpeech")


def start_voice_activity_detector(
    plugins: Sequence[Plugin], config: Config
) -> VoiceActivityDetector:
    """Voice runs without it, ending each phrase on Enter: the caller warns why."""
    chosen = require_provider(plugins, config, VoiceActivityDetector, "poltergeist-vad-silero")
    if isinstance(vad := _create(chosen, config), VoiceActivityDetector):
        return vad
    raise StartupError(
        f"voice activity detector {chosen[0]} doesn't implement VoiceActivityDetector"
    )


def _create(chosen: Chosen, config: Config) -> object:
    name, provider = chosen
    try:
        return provider.create(config.plugins[name])
    except Exception as error:
        raise StartupError(f"{_noun(provider.port)} {name} failed to start: {error}") from error


def _noun(port: type) -> str:
    return port_key(port).replace("_", " ")
