import re
from collections.abc import Callable, Mapping, Sequence
from types import MappingProxyType

from poltergeist_sdk.commands import Command, Handler, command_from


class Plugin:
    """A named set of commands. The hub finds it through the `poltergeist.plugins` entry point."""

    def __init__(self, name: str) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError(f"plugin name {name!r} must be lowercase snake_case")
        self.name = name
        self._commands: dict[str, Command] = {}

    @property
    def commands(self) -> Mapping[str, Command]:
        return MappingProxyType(self._commands)

    def command[H: Handler](self, *, examples: Sequence[str] = ()) -> Callable[[H], H]:
        """Registers `handler` as `<plugin>.<function name>` and returns it unchanged."""

        def register(handler: H) -> H:
            command = command_from(self.name, handler, examples)
            if command.spec.name in self._commands:
                raise ValueError(f"command {command.spec.name!r} is already registered")
            self._commands[command.spec.name] = command
            return handler

        return register
