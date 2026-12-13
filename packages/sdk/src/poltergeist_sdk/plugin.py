import re
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from poltergeist_sdk.commands import Command, Handler, command_from
from poltergeist_sdk.providers import Factory, port_of


class Plugin:
    """Commands and providers under one name. The hub finds it through `poltergeist.plugins`."""

    def __init__(self, name: str) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError(f"plugin name {name!r} must be lowercase snake_case")
        self.name = name
        self._commands: dict[str, Command] = {}
        self._providers: dict[type, Factory] = {}

    @property
    def commands(self) -> Mapping[str, Command]:
        return MappingProxyType(self._commands)

    @property
    def providers(self) -> Mapping[type, Factory]:
        """Factories by the port they provide. The hub calls one only if it picks this plugin."""
        return MappingProxyType(self._providers)

    def command[H: Handler](self, *, examples: Sequence[str] = ()) -> Callable[[H], H]:
        """Registers `handler` as `<plugin>.<function name>` and returns it unchanged."""

        def register(handler: H) -> H:
            command = command_from(self.name, handler, examples)
            if command.spec.name in self._commands:
                raise ValueError(f"command {command.spec.name!r} is already registered")
            self._commands[command.spec.name] = command
            return handler

        return register

    def provider[F: Factory](self, factory: F) -> F:
        """Registers `factory` for the port its return annotation names and returns it unchanged."""
        port = port_of(self.name, factory)
        if port in self._providers:
            raise ValueError(f"{self.name} already provides {port.__name__}")
        self._providers[port] = factory
        return factory
