import asyncio
import stat
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel

from felix_hub.adapters.job_file import JobFile
from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.commands import CommandRegistry
from felix_hub.application.intents import Intent
from felix_hub.application.jobs import InMemory, Jobs, Scheduled
from felix_hub.application.replies import Arg, Replies
from felix_protocol import Actor, Reply, TimerElapsed
from felix_runtime.state import StateError
from felix_sdk import Context, Job, Plugin

KITCHEN = Actor(node="kitchen")
ENDED = TimerElapsed(duration=timedelta(minutes=5))


class Packs:
    languages = frozenset({"en", "ru"})

    def say(self, language: str, message: str, _: Mapping[str, Arg]) -> str:
        return f"{language} {message}"


REPLIES = Replies(Packs(), default="en", zone=UTC)


class Nodes:
    """Says what it's asked to on the nodes that are `connected`, after `delay` seconds; `""`
    alone: none is."""

    def __init__(self, *connected: str, delay: float = 0) -> None:
        self.connected = set(connected or ["kitchen"]) - {""}
        self.delay = delay
        self.said: list[tuple[str, str, str]] = []
        self.within: list[float] = []

    async def announce(self, node: str, answer: Answer, *, within: float) -> bool:
        self.within.append(within)
        await asyncio.sleep(self.delay)
        if node not in self.connected:
            return False
        self.said.append((node, await answer.text(), answer.language))
        return True

    async def any_connected(self, *, within: float) -> bool:
        with suppress(TimeoutError):
            async with asyncio.timeout(within):
                await until(lambda: bool(self.connected))
        return bool(self.connected)


def soon(seconds: float = 0.05) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)


def scheduled(at: datetime, node: str = "kitchen") -> Scheduled:
    return Scheduled(
        id=f"{node}-{at.timestamp()}",
        at=at,
        plugin="timers",
        actor=Actor(node=node),
        language="ru",
        announce=ENDED.model_dump(mode="json"),
    )


def running[T](jobs: Jobs, nodes: Nodes, test: Callable[[], Awaitable[T]]) -> T:
    """`test` while `jobs` run."""

    async def main() -> T:
        run = asyncio.create_task(jobs.run(nodes))
        try:
            return await asyncio.wait_for(test(), timeout=5)
        finally:
            run.cancel()

    return asyncio.run(main())


async def until(condition: Callable[[], bool]) -> None:
    while not condition():  # noqa: ASYNC110 - jobs have no event for each state
        await asyncio.sleep(0.01)


def test_a_due_job_is_said_on_its_node_in_its_turns_language() -> None:
    store, nodes = InMemory(), Nodes()
    jobs = Jobs(store, REPLIES)

    async def wait() -> None:
        await jobs.of("timers", KITCHEN, "ru").schedule(soon(), announce=ENDED)
        assert store.jobs, "kept before it's due"
        await until(lambda: bool(nodes.said))

    running(jobs, nodes, wait)
    assert nodes.said == [("kitchen", "ru timer_elapsed", "ru")]
    assert store.jobs == []


def test_a_sooner_job_wakes_the_scheduler() -> None:
    nodes = Nodes()
    jobs = Jobs(InMemory(), REPLIES)

    async def wait() -> None:
        mine = jobs.of("timers", KITCHEN, "en")
        await mine.schedule(soon(3600), announce=ENDED)
        await asyncio.sleep(0.05)  # the scheduler sleeps until the hour is up
        await mine.schedule(soon(), announce=ENDED)
        await until(lambda: bool(nodes.said))

    running(jobs, nodes, wait)


def test_jobs_survive_a_restart() -> None:
    store = InMemory()
    first = Jobs(store, REPLIES)
    job = asyncio.run(first.of("timers", KITCHEN, "ru").schedule(soon(3600), announce=ENDED))
    assert Jobs(store, REPLIES).scheduled("timers", "kitchen") == [job]


def test_a_job_due_while_the_hub_was_down_is_said_at_start() -> None:
    nodes = Nodes()
    jobs = Jobs(InMemory([scheduled(datetime.now(UTC) - timedelta(seconds=5))]), REPLIES)
    running(jobs, nodes, lambda: until(lambda: bool(nodes.said)))
    [within] = nodes.within
    assert 54 < within < 55.1, "the rest of the 60 s"


@pytest.mark.parametrize(
    ("late", "nodes"),
    [(61, Nodes()), (0, Nodes("bedroom"))],
    ids=["due over 60 s ago", "its node never came"],
)
def test_a_job_not_said_in_time_is_dropped_and_logged(
    late: float, nodes: Nodes, caplog: pytest.LogCaptureFixture
) -> None:
    store = InMemory([scheduled(datetime.now(UTC) - timedelta(seconds=late))])
    jobs = Jobs(store, REPLIES)
    running(jobs, nodes, lambda: until(lambda: not store.jobs))
    assert nodes.said == []
    assert "kitchen: dropped a job of timers: not said within 60 s of due: ru timer_elapsed" in (
        caplog.text
    )


def test_a_command_sees_only_its_plugins_jobs_from_its_node_soonest_first() -> None:
    jobs = Jobs(InMemory(), REPLIES)

    async def schedule() -> tuple[list[Job], list[Job]]:
        later = await jobs.of("timers", KITCHEN, "ru").schedule(soon(60), announce=ENDED)
        sooner = await jobs.of("timers", KITCHEN, "ru").schedule(soon(30), announce=ENDED)
        await jobs.of("timers", Actor(node="bedroom"), "ru").schedule(soon(), announce=ENDED)
        await jobs.of("alarms", KITCHEN, "ru").schedule(soon(), announce=ENDED)
        return await jobs.of("timers", KITCHEN, "en").scheduled(), [sooner, later]

    seen, expected = asyncio.run(schedule())
    assert seen == expected


def test_a_job_can_be_cancelled_once_by_its_plugin() -> None:
    store = InMemory()
    jobs = Jobs(store, REPLIES)

    async def cancel() -> list[bool]:
        job = await jobs.of("timers", KITCHEN, "ru").schedule(soon(60), announce=ENDED)
        return [
            await jobs.of("alarms", KITCHEN, "ru").cancel(job),
            await jobs.of("timers", KITCHEN, "ru").cancel(job),
            await jobs.of("timers", KITCHEN, "ru").cancel(job),
        ]

    assert asyncio.run(cancel()) == [False, True, False]
    assert store.jobs == []


def test_a_job_being_said_cant_be_cancelled() -> None:
    nodes = Nodes(delay=0.2)
    jobs = Jobs(InMemory(), REPLIES)

    async def cancel() -> bool:
        mine = jobs.of("timers", KITCHEN, "ru")
        job = await mine.schedule(soon(0), announce=ENDED)
        await until(lambda: bool(nodes.within))
        return await mine.cancel(job)

    assert running(jobs, nodes, cancel) is False


@pytest.mark.parametrize(
    ("at", "announce", "problem"),
    [
        (datetime(2026, 12, 17, 12), ENDED, "without a time zone"),  # noqa: DTZ001 - the point
        (soon(), Reply(kind="unknown"), "isn't a reply kind"),
    ],
    ids=["naive time", "unknown kind"],
)
def test_a_job_needs_a_zone_and_a_reply_kind(at: datetime, announce: Reply, problem: str) -> None:
    mine = Jobs(InMemory(), REPLIES).of("timers", KITCHEN, "ru")
    with pytest.raises(ValueError, match=problem):
        asyncio.run(mine.schedule(at, announce=announce))


class Full(InMemory):
    def save(self, jobs: object) -> None:  # noqa: ARG002 - the port's signature
        raise StateError("jobs.json: No space left on device")


def test_a_job_that_cant_be_kept_isnt_scheduled() -> None:
    jobs = Jobs(Full(), REPLIES)
    with pytest.raises(StateError):
        asyncio.run(jobs.of("timers", KITCHEN, "ru").schedule(soon(60), announce=ENDED))
    assert jobs.scheduled("timers", "kitchen") == []


class Start:
    async def match(self, text: str, language: str) -> Intent | None:  # noqa: ARG002 - the port's signature
        return Intent("timers.start")


def test_a_command_schedules_from_its_actors_node_in_the_turns_language() -> None:
    plugin = Plugin("timers")

    @plugin.command()
    async def start(ctx: Context) -> None:
        await ctx.jobs.schedule(soon(60), announce=ENDED)

    store = InMemory()
    jobs = Jobs(store, REPLIES)
    assistant = Assistant(Start(), CommandRegistry(plugin.commands.values()), REPLIES, jobs)
    asyncio.run(assistant.answer("start", actor=KITCHEN, heard_in="ru"))
    [job] = store.jobs
    assert (job.plugin, job.actor, job.language) == ("timers", KITCHEN, "ru")


def test_the_job_file_keeps_jobs_for_its_user_alone(tmp_path: Path) -> None:
    path = tmp_path / "felix" / "jobs.json"
    file = JobFile(path)
    assert file.load() == []
    job = scheduled(soon(60))
    file.save([job])
    assert JobFile(path).load() == [job]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_broken_job_file_names_itself(tmp_path: Path) -> None:
    path = tmp_path / "jobs.json"
    path.write_text('[{"id": "1"}]')
    with pytest.raises(StateError, match=r"jobs\.json"):
        JobFile(path).load()


class Next(BaseModel):
    at: datetime | None = None
    """The next ring; none: it rings once."""


def alarms() -> tuple[Plugin, list[str]]:
    """A plugin whose job rings, says it rang, and sets its next ring; `ran` gets each actor."""
    plugin = Plugin("alarms")
    ran: list[str] = []

    @plugin.job
    async def ring(after: Next, ctx: Context) -> TimerElapsed:
        ran.append(ctx.actor.node)
        if after.at:
            await ctx.jobs.schedule(after.at, run=ring, args=Next(at=after.at + timedelta(days=1)))
        return ENDED

    return plugin, ran


def handled(plugin: Plugin, store: InMemory) -> Jobs:
    return Jobs(store, REPLIES, CommandRegistry(plugin.job_handlers.values()))


def due(ago: float, after: Next) -> Scheduled:
    at = datetime.now(UTC) - timedelta(seconds=ago)
    job = scheduled(at).model_copy(update={"plugin": "alarms", "announce": None})
    return job.model_copy(update={"run": "alarms.ring", "args": after.model_dump(mode="json")})


def test_a_due_handler_runs_as_its_actor_and_its_reply_is_said() -> None:
    plugin, ran = alarms()
    store, nodes = InMemory(), Nodes()
    jobs = handled(plugin, store)

    async def wait() -> None:
        ring = plugin.job_handlers["alarms.ring"].handler
        await jobs.of("alarms", KITCHEN, "ru").schedule(soon(), run=ring, args=Next())
        await until(lambda: bool(nodes.said))

    running(jobs, nodes, wait)
    assert ran == ["kitchen"]
    assert nodes.said == [("kitchen", "ru timer_elapsed", "ru")]
    assert store.jobs == []


@pytest.mark.parametrize("ago", [0, 61], ids=["due now", "too late to say"])
def test_a_due_handler_sets_its_next_job_even_if_it_isnt_said(ago: float) -> None:
    plugin, ran = alarms()
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    store, nodes = InMemory([due(ago, Next(at=tomorrow))]), Nodes()
    jobs = handled(plugin, store)
    running(
        jobs, nodes, lambda: until(lambda: len(store.jobs) == 1 and store.jobs[0].at == tomorrow)
    )
    assert ran == ["kitchen"]
    [next_ring] = store.jobs
    assert (next_ring.run, next_ring.actor, next_ring.language) == ("alarms.ring", KITCHEN, "ru")
    assert next_ring.args == {
        "at": (tomorrow + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    }


def test_a_handler_run_again_after_a_restart_sets_its_next_job_once() -> None:
    plugin, _ = alarms()
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    store, nodes = InMemory([due(0, Next(at=tomorrow)), due(1, Next(at=tomorrow))]), Nodes()
    jobs = handled(plugin, store)
    running(jobs, nodes, lambda: until(lambda: len(nodes.said) == 2))
    assert [job.at for job in store.jobs] == [tomorrow]


def test_a_handler_that_fails_says_nothing(caplog: pytest.LogCaptureFixture) -> None:
    plugin = Plugin("alarms")

    @plugin.job
    async def ring() -> TimerElapsed:
        raise RuntimeError("broken")

    store, nodes = InMemory([due(0, Next())]), Nodes()
    running(handled(plugin, store), nodes, lambda: until(lambda: not store.jobs))
    assert nodes.said == []
    assert "kitchen: alarms.ring failed, so its job says nothing" in caplog.text


def test_a_job_runs_only_its_own_plugins_handler() -> None:
    plugin, _ = alarms()
    ring = plugin.job_handlers["alarms.ring"].handler
    jobs = handled(plugin, InMemory())
    with pytest.raises(ValueError, match=r"timers\.ring, which isn't its @plugin\.job"):
        asyncio.run(jobs.of("timers", KITCHEN, "ru").schedule(soon(), run=ring, args=Next()))
    with pytest.raises(ValueError, match="without a reply or a handler, or both"):
        asyncio.run(jobs.of("alarms", KITCHEN, "ru").schedule(soon(), run=ring, announce=ENDED))


class Packs2(Packs):
    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:
        return f"{language} {message} {args['node']}" if "node" in args else f"{language} {message}"


def elsewhere(ago: float = 0) -> Scheduled:
    return scheduled(datetime.now(UTC) - timedelta(seconds=ago)).model_copy(
        update={"elsewhere": True}
    )


def said_by(nodes: Nodes, store: InMemory) -> list[tuple[str, str, str]]:
    replies = Replies(Packs2(), default="en", zone=UTC)
    running(Jobs(store, replies), nodes, lambda: until(lambda: not store.jobs))
    return sorted(nodes.said)


def test_a_job_said_elsewhere_rings_at_home_while_its_node_is_there() -> None:
    nodes = Nodes("kitchen", "bedroom")
    assert said_by(nodes, InMemory([elsewhere()])) == [("kitchen", "ru timer_elapsed", "ru")]


def test_a_job_said_elsewhere_rings_on_every_other_node_then_says_why() -> None:
    nodes = Nodes("bedroom", "hall")
    why = "ru timer_elapsed ru said_elsewhere kitchen"
    assert said_by(nodes, InMemory([elsewhere()])) == [("bedroom", why, "ru"), ("hall", why, "ru")]


def test_a_job_said_elsewhere_waits_for_the_first_node_back() -> None:
    nodes = Nodes("")

    async def back() -> None:
        await asyncio.sleep(0.05)
        nodes.connected.add("bedroom")

    async def main() -> list[tuple[str, str, str]]:
        coming = asyncio.create_task(back())
        store = InMemory([elsewhere()])
        replies = Replies(Packs2(), default="en", zone=UTC)
        run = asyncio.create_task(Jobs(store, replies).run(nodes))
        await asyncio.wait_for(until(lambda: not store.jobs), timeout=5)
        run.cancel()
        await coming
        return nodes.said

    why = "ru timer_elapsed ru said_elsewhere kitchen"
    assert asyncio.run(main()) == [("bedroom", why, "ru")]


def test_a_job_said_elsewhere_is_dropped_if_no_node_comes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    nodes = Nodes("")
    assert said_by(nodes, InMemory([elsewhere(ago=59.9)])) == []
    assert "kitchen: dropped a job of timers: not said within 60 s of due" in caplog.text
