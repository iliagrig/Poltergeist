import logging
from collections.abc import Iterable

from pydantic import JsonValue

from poltergeist_protocol import CommandSpec, ErrorCode, Failed, Outcome, Succeeded
from poltergeist_sdk import Command, CommandError, Context

log = logging.getLogger(__name__)


class CommandRegistry:
    """Runs commands by name. Every ending becomes an Outcome, so callers never see exceptions.

    Failure messages are for the log: they're in the plugin developer's language.
    """

    def __init__(self, commands: Iterable[Command]) -> None:
        self._commands: dict[str, Command] = {}
        for command in commands:
            if command.spec.name in self._commands:
                raise ValueError(f"two plugins define {command.spec.name!r}")
            self._commands[command.spec.name] = command

    @property
    def specs(self) -> list[CommandSpec]:
        return [command.spec for command in self._commands.values()]

    async def invoke(self, name: str, args: JsonValue, ctx: Context) -> Outcome:
        command = self._commands.get(name)
        if command is None:
            return Failed(code=ErrorCode.UNKNOWN_COMMAND, message=f"There's no command {name}.")
        try:
            result = await command.run(ctx, args)
        except CommandError as error:
            log.info("command %s failed: %s: %s", name, error.code, error.message)
            return Failed(code=error.code, message=error.message)
        except Exception:
            log.exception("command %s crashed", name)
            return Failed(code=ErrorCode.INTERNAL_ERROR, message=f"{name} crashed.")
        return Succeeded(result=result)
