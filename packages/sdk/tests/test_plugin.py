import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel, TypeAdapter

from felix_protocol import Actor, ErrorCode
from felix_sdk import CommandError, Context, Plugin
from felix_sdk.testing import FakeContext


class Start(BaseModel):
    duration: timedelta


class Started(BaseModel):
    ends_at: datetime


class Busy(BaseModel):
    timers: int


NOON = datetime(2026, 12, 13, 12, tzinfo=UTC)


def timers() -> Plugin:
    plugin = Plugin("timers")

    @plugin.command(examples=["set a timer"])
    async def start(args: Start) -> Started:
        """Start a countdown."""
        return Started(ends_at=NOON + args.duration)

    @plugin.command()
    async def owner(ctx: Context) -> Started:
        raise CommandError("not_yours", f"{ctx.actor.user} owns no timers")

    @plugin.command()
    async def clear() -> None:
        pass

    @plugin.command()
    async def restart() -> Started | Busy:
        return Busy(timers=2)

    return plugin


def test_spec_comes_from_the_function() -> None:
    spec = timers().commands["timers.start"].spec
    assert (spec.description, spec.examples) == ("Start a countdown.", ("set a timer",))
    assert spec.args_schema == Start.model_json_schema()
    assert spec.result_schema == Started.model_json_schema()


def test_a_command_may_return_one_of_several_models() -> None:
    command = timers().commands["timers.restart"]
    assert command.spec.result_schema == TypeAdapter(Started | Busy).json_schema()
    assert asyncio.run(command.run(FakeContext(), None)) == {"timers": 2}


def test_run_takes_and_returns_json() -> None:
    command = timers().commands["timers.start"]
    result = asyncio.run(command.run(FakeContext(), {"duration": "PT5M"}))
    assert result == {"ends_at": "2026-12-13T12:05:00Z"}


def test_run_passes_the_context() -> None:
    command = timers().commands["timers.owner"]
    with pytest.raises(CommandError, match="ann owns no timers"):
        asyncio.run(command.run(FakeContext(Actor(node="test", user="ann")), None))


def test_run_without_args_or_result() -> None:
    assert asyncio.run(timers().commands["timers.clear"].run(FakeContext(), None)) is None


def test_invalid_args_fail_with_a_code() -> None:
    command = timers().commands["timers.start"]
    with pytest.raises(CommandError) as failure:
        asyncio.run(command.run(FakeContext(), {"duration": "soon"}))
    assert failure.value.code == ErrorCode.INVALID_ARGS


def test_decorator_returns_the_handler_unchanged() -> None:
    plugin = Plugin("clock")

    @plugin.command()
    async def now() -> Started:
        return Started(ends_at=NOON)

    assert asyncio.run(now()).ends_at == NOON


async def noop() -> None:
    pass


def not_async() -> None:
    pass


async def unknown_param(count: int) -> None:
    pass


async def returns_text() -> str:
    return "done"


async def returns_text_or_a_model() -> str | Started:
    return "done"


@pytest.mark.parametrize(
    "handler", [not_async, unknown_param, returns_text, returns_text_or_a_model]
)
def test_bad_handlers_fail_at_registration(handler: object) -> None:
    with pytest.raises(TypeError):
        Plugin("bad").command()(handler)  # type: ignore[type-var]


def test_names_are_unique_and_snake_case() -> None:
    plugin = Plugin("clock")
    plugin.command()(noop)
    with pytest.raises(ValueError, match="already registered"):
        plugin.command()(noop)
    with pytest.raises(ValueError, match="snake_case"):
        Plugin("Clock")


def test_a_job_handler_is_no_command() -> None:
    plugin = Plugin("alarms")

    @plugin.job
    async def ring(ctx: Context) -> Started:
        return Started(ends_at=NOON if ctx.actor.node == "test" else NOON + timedelta(hours=1))

    assert list(plugin.job_handlers) == ["alarms.ring"]
    assert plugin.commands == {}
    ran = asyncio.run(plugin.job_handlers["alarms.ring"].run(FakeContext(), None))
    assert ran == {"ends_at": "2026-12-13T12:00:00Z"}
    with pytest.raises(ValueError, match="already registered"):
        plugin.job(ring)
