"""Provider ports: capabilities the hub takes from plugins, see docs/adr/0008."""

import inspect
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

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


PORTS: tuple[type, ...] = (Embedder, LanguageDetector)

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
