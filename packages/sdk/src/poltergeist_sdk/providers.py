"""Provider ports: capabilities the hub takes from plugins, see docs/adr/0008."""

import inspect
from collections.abc import AsyncIterable, AsyncIterator, Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Final, Protocol, runtime_checkable

from pydantic import BaseModel


@runtime_checkable
class Embedder(Protocol):
    """Phrases to vectors: close meanings, close vectors. See docs/architecture/intents.md."""

    @property
    def threshold(self) -> float:
        """The nearest example is at least this similar."""
        ...

    @property
    def margin(self) -> float:
        """And at least this far ahead of the runner-up command."""
        ...

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


@runtime_checkable
class LanguageDetector(Protocol):
    """A phrase's language. See docs/architecture/dialog.md#language-of-a-turn."""

    async def detect(self, text: str, among: Collection[str]) -> str | None:
        """One of `among`, codes as the language packs name them; None if unsure."""
        ...


SAMPLE_RATE: Final = 16_000
"""Of the audio speech to text takes: 16-bit mono PCM."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None
    """One of the languages asked for; None if unsure."""


@runtime_checkable
class SpeechToText(Protocol):
    """Speech to text as it's recorded. See docs/architecture/voice.md."""

    async def transcribe(self, audio: AsyncIterable[bytes], among: Collection[str]) -> Transcript:
        """`audio` at `SAMPLE_RATE`; returns once it ends. Languages as the packs name them."""
        ...


@runtime_checkable
class TextToSpeech(Protocol):
    """Text to speech as it's synthesized. See docs/architecture/voice.md."""

    @property
    def sample_rate(self) -> int:
        """Of the audio `synthesize` yields: 16-bit mono PCM."""
        ...

    def synthesize(self, text: str, language: str) -> AsyncIterator[bytes]:
        """Audio of `text`, a chunk at a time; `language` as the packs name it."""
        ...


@runtime_checkable
class VoiceActivityDetector(Protocol):
    """Where speech is in audio, so a phrase can end on a pause. See docs/architecture/voice.md."""

    def listen(self) -> Callable[[bytes], bool]:
        """A check for one audio stream: whether its next chunk holds speech.

        Chunks: audio at `SAMPLE_RATE`, any length. Runs in the event loop: keep it fast.
        """
        ...


PORTS: tuple[type, ...] = (
    Embedder,
    LanguageDetector,
    SpeechToText,
    TextToSpeech,
    VoiceActivityDetector,
)

type Factory = Callable[..., object]


@dataclass(frozen=True)
class Provider:
    """A plugin's factory for a port. The hub calls it only if it picks this plugin."""

    port: type
    factory: Factory
    config_param: str | None = None

    def create(self, config: BaseModel | None) -> object:
        """Calls the factory, with the plugin's settings if it asks for them."""
        return self.factory(**{self.config_param: config} if self.config_param else {})


def provider_from(plugin: str, factory: Factory, config_model: type[BaseModel] | None) -> Provider:
    """The port is the factory's return annotation, as commands pick parameters by type."""
    where = f"{plugin}: {factory.__qualname__}"
    hints = inspect.get_annotations(factory, eval_str=True)
    config_param = None
    for name in inspect.signature(factory).parameters:
        if config_model is not None and hints.get(name) is config_model and config_param is None:
            config_param = name
        else:
            raise TypeError(f"{where}: {name!r} must be the plugin's config")
    annotation: object = hints.get("return")
    for port in PORTS:
        if port is annotation:
            return Provider(port, factory, config_param)
    names = ", ".join(port.__name__ for port in PORTS)
    raise TypeError(f"{where} must be annotated to return a port: {names}")
