"""Plain async functions become commands with a JSON contract: docs/adr/0004, docs/adr/0007."""

import inspect
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from types import NoneType, UnionType
from typing import TypeIs, get_args

from pydantic import BaseModel, JsonValue, TypeAdapter, ValidationError

from felix_protocol import CommandSpec, ErrorCode
from felix_sdk.context import Context

type Handler = Callable[..., Awaitable[BaseModel | None]]


class CommandError(Exception):
    """An expected failure, such as a timer that doesn't exist. The message is for the log."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Command:
    """A handler with its spec. Callers pass and get JSON; the handler sees typed models."""

    spec: CommandSpec
    handler: Handler
    context_param: str | None
    args_param: str | None
    args_model: type[BaseModel] | None
    config_param: str | None = None
    config: BaseModel | None = None

    def configured(self, config: BaseModel | None) -> Command:
        """This command with its plugin's settings, which the handler gets if it asks."""
        return replace(self, config=config)

    async def run(self, ctx: Context, args: JsonValue) -> JsonValue:
        kwargs: dict[str, object] = {}
        if self.context_param:
            kwargs[self.context_param] = ctx
        if self.config_param:
            if self.config is None:
                raise RuntimeError(f"{self.spec.name} runs without its plugin's settings")
            kwargs[self.config_param] = self.config
        if self.args_param and self.args_model:
            try:
                kwargs[self.args_param] = self.args_model.model_validate(args or {})
            except ValidationError as error:
                raise CommandError(ErrorCode.INVALID_ARGS, str(error)) from error
        result = await self.handler(**kwargs)
        return None if result is None else result.model_dump(mode="json")


def command_from(
    plugin: str,
    handler: Handler,
    examples: Sequence[str],
    config_model: type[BaseModel] | None = None,
) -> Command:
    """Reads the handler's signature: parameters are picked by type, not position."""
    where = f"{plugin}: {handler.__qualname__}"
    if not inspect.iscoroutinefunction(handler):
        raise TypeError(f"{where} must be an async def")

    hints = inspect.get_annotations(handler, eval_str=True)
    context_param = args_param = config_param = None
    args_model = None
    for name in inspect.signature(handler).parameters:
        hint = hints.get(name)
        if hint is Context and context_param is None:
            context_param = name
        elif config_model is not None and hint is config_model and config_param is None:
            config_param = name
        elif _is_model(hint) and args_model is None:
            args_param, args_model = name, hint
        else:
            raise TypeError(f"{where}: {name!r} must be a Context, the config or the args model")

    result = hints.get("return")
    if (models := _result_models(result)) is None:
        raise TypeError(f"{where} must return a pydantic model, one of several, or None")

    spec = CommandSpec(
        name=f"{plugin}.{handler.__name__}",
        description=inspect.getdoc(handler) or "",
        examples=tuple(examples),
        args_schema=args_model.model_json_schema() if args_model else None,
        result_schema=TypeAdapter(result).json_schema() if models and result is not None else None,
    )
    return Command(spec, handler, context_param, args_param, args_model, config_param)


def _result_models(hint: object) -> tuple[type[BaseModel], ...] | None:
    """The models a handler returns, such as `A | B | None`; None if it returns anything else."""
    options = get_args(hint) if isinstance(hint, UnionType) else (hint,)
    models = tuple(option for option in options if option not in {None, NoneType})
    return models if all(_is_model(model) for model in models) else None


def _is_model(hint: object) -> TypeIs[type[BaseModel]]:
    return isinstance(hint, type) and issubclass(hint, BaseModel)
