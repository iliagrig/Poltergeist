import re
import tomllib
from collections.abc import Callable, Mapping, Sequence
from importlib.resources.abc import Traversable
from types import MappingProxyType

from poltergeist_sdk.commands import Command, Handler, command_from


class Plugin:
    """A named set of commands. The hub finds it through the `poltergeist.plugins` entry point.

    `replies` is a folder with one `<language>.toml` per language, mapping a command
    to the template the hub answers with, e.g. `now = "It's {time:time}."`.
    """

    def __init__(self, name: str, *, replies: Traversable | None = None) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
            raise ValueError(f"plugin name {name!r} must be lowercase snake_case")
        self.name = name
        self._replies = replies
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

    def replies(self, language: str) -> dict[str, str]:
        """Reply templates in `language`, keyed by full command name; empty if none."""
        if not re.fullmatch(r"[a-z]{2,3}", language):
            raise ValueError(f"language {language!r} must be an ISO 639 code like 'en'")
        file = self._replies / f"{language}.toml" if self._replies else None
        if file is None or not file.is_file():
            return {}
        templates = tomllib.loads(file.read_text(encoding="utf-8"))
        unknown = {f"{self.name}.{key}" for key in templates} - self._commands.keys()
        if unknown:
            raise ValueError(f"{file}: replies for unknown commands {sorted(unknown)}")
        return {f"{self.name}.{key}": str(template) for key, template in templates.items()}
