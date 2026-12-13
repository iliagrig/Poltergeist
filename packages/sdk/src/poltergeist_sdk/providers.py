"""Provider ports: capabilities the hub takes from plugins, see docs/adr/0008."""

import inspect
from collections.abc import Callable, Sequence
from typing import Protocol, runtime_checkable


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


PORTS: tuple[type, ...] = (Embedder,)

type Factory = Callable[[], object]


def port_of(plugin: str, factory: Factory) -> type:
    """The port a factory provides: its return annotation, as commands pick parameters by type."""
    where = f"{plugin}: {factory.__qualname__}"
    if any(p.default is p.empty for p in inspect.signature(factory).parameters.values()):
        raise TypeError(f"{where} must take no arguments")
    annotation: object = inspect.get_annotations(factory, eval_str=True).get("return")
    for port in PORTS:
        if port is annotation:
            return port
    names = ", ".join(port.__name__ for port in PORTS)
    raise TypeError(f"{where} must be annotated to return a port: {names}")
