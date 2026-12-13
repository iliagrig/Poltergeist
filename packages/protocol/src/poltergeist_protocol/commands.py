"""Commands: what plugins offer, who calls them and how calls end. See docs/adr/0004."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, JsonValue

type JsonSchema = dict[str, JsonValue]


class Actor(BaseModel, frozen=True):
    """Who started a command: a user, through a node."""

    node: str
    user: str | None = None


class CommandSpec(BaseModel, frozen=True):
    """Everything a caller in any language needs to invoke a command."""

    name: str = Field(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$", examples=["clock.now"])
    description: str = ""
    examples: tuple[str, ...] = ()
    args_schema: JsonSchema | None = None
    result_schema: JsonSchema | None = None


class ErrorCode(StrEnum):
    """Failure codes the platform itself reports. Plugins add their own."""

    UNKNOWN_COMMAND = "unknown_command"
    INVALID_ARGS = "invalid_args"
    INTERNAL_ERROR = "internal_error"


class Succeeded(BaseModel, frozen=True):
    status: Literal["succeeded"] = "succeeded"
    result: JsonValue = None


class Failed(BaseModel, frozen=True):
    status: Literal["failed"] = "failed"
    code: str
    message: str


type Outcome = Annotated[Succeeded | Failed, Field(discriminator="status")]
