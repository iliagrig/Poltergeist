import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel

from poltergeist_protocol import Actor, ErrorCode
from poltergeist_sdk import CommandError, Context, Plugin
from poltergeist_sdk.testing import FakeContext


class Start(BaseModel):
    duration: timedelta


class Started(BaseModel):
    ends_at: datetime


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

    return plugin


def test_spec_comes_from_the_function() -> None:
    spec = timers().commands["timers.start"].spec
    assert (spec.description, spec.examples) == ("Start a countdown.", ("set a timer",))
    assert spec.args_schema == Start.model_json_schema()
    assert spec.result_schema == Started.model_json_schema()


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


@pytest.mark.parametrize("handler", [not_async, unknown_param, returns_text])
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


def test_replies_load_per_language(tmp_path: Path) -> None:
    (tmp_path / "en.toml").write_text('start = "Timer set."\n')
    plugin = Plugin("timers", replies=tmp_path)
    plugin.command()(noop)
    plugin.command()(start)
    assert plugin.replies("en") == {"timers.start": "Timer set."}
    assert plugin.replies("ru") == {}


def test_replies_for_unknown_commands_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "en.toml").write_text('stop = "Stopped."\n')
    with pytest.raises(ValueError, match=r"timers\.stop"):
        Plugin("timers", replies=tmp_path).replies("en")


def test_language_cant_escape_the_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ISO 639"):
        Plugin("timers", replies=tmp_path).replies("../secrets")


async def start() -> None:
    pass
