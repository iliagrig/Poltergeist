import asyncio
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

import pytest
from pydantic import BaseModel

from felix_hub.application import agent as agent_module
from felix_hub.application.agent import IGNORE, SYSTEM, Agent, readable
from felix_hub.application.assistant import Answer, Assistant
from felix_hub.application.commands import CommandRegistry
from felix_hub.application.conversation import Conversations
from felix_hub.application.intents import Intent
from felix_hub.application.jobs import InMemory, Jobs
from felix_hub.application.replies import Arg, Replies
from felix_protocol import Actor, Alarms, CurrentTime, ListedAlarm, TimeIn, WeekdayOf
from felix_sdk import (
    CommandError,
    Context,
    LanguageModel,
    Message,
    Plugin,
    Replay,
    Tool,
    ToolCall,
    ToolResult,
)
from felix_sdk.testing import FakeLanguageModel, Step

VIENNA = ZoneInfo("Europe/Vienna")
NOW = datetime(2026, 12, 17, 13, 5, tzinfo=UTC)
"""Thursday 14:05 at home."""
ANN = Actor(node="kitchen", user="ann")
BOB = Actor(node="bedroom", user="bob")
WAR_AND_PEACE = "кто написал «Войну и мир»"


class Minutes(BaseModel):
    minutes: int


class Seen(BaseModel):
    node: str
    zone: str


def clock(meeting: asyncio.Barrier | None = None) -> Plugin:
    plugin = Plugin("clock")

    @plugin.command()
    async def now() -> CurrentTime:
        """Tell the current time."""
        return CurrentTime(time=NOW)

    @plugin.command()
    async def tokyo() -> TimeIn:
        return TimeIn(time=NOW, zone=ZoneInfo("Asia/Tokyo"))

    @plugin.command()
    async def weekday() -> WeekdayOf:
        return WeekdayOf(date=date(2027, 5, 9))

    @plugin.command()
    async def alarm() -> None:
        raise CommandError("no_alarm", "No alarm is set.")

    @plugin.command()
    async def wait(how_long: Minutes) -> None:
        await asyncio.sleep(how_long.minutes * 60)

    @plugin.command()
    async def meet() -> None:
        """Returns once every call meets: only calls that run together do."""
        assert meeting is not None
        await meeting.wait()

    @plugin.command()
    async def whose(ctx: Context) -> Seen:
        return Seen(node=ctx.actor.node, zone=str(ctx.zone))

    return plugin


class Misses:
    """A fast path that misses every phrase."""

    async def match(self, text: str, language: str) -> Intent | None:  # noqa: ARG002 - the port's signature
        return None


class Packs:
    def __init__(self) -> None:
        self.languages = frozenset({"en", "ru"})

    def say(self, language: str, message: str, args: Mapping[str, Arg]) -> str:  # noqa: ARG002 - the port's signature
        return f"{language} {message}"


async def asked_in(
    model: LanguageModel,
    text: str = WAR_AND_PEACE,
    *,
    meeting: asyncio.Barrier | None = None,
    read: int | None = None,
    pause: float = 0,
) -> str:
    """The answer, its first `read` pieces only if given, read `pause` seconds apart."""
    replies = Replies(Packs(), default="en", zone=VIENNA)
    commands = CommandRegistry(clock(meeting).commands.values())
    jobs = Jobs(InMemory(), replies)
    agent = Agent(model, commands, jobs, zone=lambda: VIENNA, now=lambda: NOW)
    assistant = Assistant(Misses(), commands, replies, jobs, agent=agent)
    answer = await assistant.answer(text, actor=ANN, heard_in="ru")
    pieces = aiter(answer)
    async for _ in pieces:
        await asyncio.sleep(pause)
        if read is not None and len(answer.said.split("|")) >= read:
            break
    return answer.said


def answered(model: LanguageModel, text: str = WAR_AND_PEACE) -> str:
    return asyncio.run(asked_in(model, text))


def test_a_phrase_the_fast_path_misses_is_answered_as_the_llm_writes_it() -> None:
    model = FakeLanguageModel([["Лев ", "Толстой."]])
    assert answered(model) == "Лев Толстой."
    [asked] = model.asked
    assert asked.system == SYSTEM
    assert asked.messages == [
        Message(
            "user",
            text=f"Phrase: {WAR_AND_PEACE}\nAnswer in: ru\n"
            "Home time: Thursday 2026-12-17 14:05, Europe/Vienna",
        )
    ]


def test_every_command_is_a_tool_by_its_name_docstring_and_arguments() -> None:
    model = FakeLanguageModel([["Ок."]])
    answered(model)
    *commands, last = model.asked[0].tools
    assert last == IGNORE
    tools = {tool.name: tool for tool in commands}
    assert list(tools) == sorted(tools)
    assert tools["clock-now"] == Tool(
        "clock-now", "Tell the current time.", {"type": "object", "properties": {}}
    )
    assert tools["clock-wait"].parameters["required"] == ["minutes"]


def test_the_agent_runs_the_commands_it_calls_and_words_their_results() -> None:
    call = ToolCall("1", "clock-now", {})
    thought = Replay([{"type": "thinking", "signature": "s1"}])
    model = FakeLanguageModel([[call, thought], ["Сейчас 14:05."]])
    assert answered(model, "который час") == "Сейчас 14:05."
    question, *_ = model.asked[0].messages
    assert model.asked[1].messages == [
        question,
        Message("assistant", calls=[call], replay=thought),
        Message(
            "user",
            results=[
                ToolResult("1", {"kind": "current_time", "time": "Thursday 2026-12-17 14:05"})
            ],
        ),
    ]


def test_results_need_no_computing() -> None:
    tokyo = TimeIn(time=NOW, zone=ZoneInfo("Asia/Tokyo")).model_dump(mode="json")
    assert readable(tokyo, VIENNA) == {
        "kind": "time_in",
        "time": "Thursday 2026-12-17 22:05",
        "zone": "Asia/Tokyo",
    }
    victory_day = WeekdayOf(date=date(2027, 5, 9)).model_dump(mode="json")
    assert readable(victory_day, VIENNA) == {"kind": "weekday_of", "date": "Sunday 2027-05-09"}
    assert readable({"seconds": 3}, VIENNA) == {"seconds": 3}
    assert readable({"kind": "current_time"}, VIENNA) == {"kind": "current_time"}


def test_instants_in_a_list_need_no_computing_either() -> None:
    alarm = ListedAlarm(at=NOW + timedelta(days=1), days=frozenset({"friday", "monday"}))
    alarms = Alarms(alarms=(alarm,)).model_dump(mode="json")
    assert readable(alarms, VIENNA) == {
        "kind": "alarms",
        "alarms": [{"at": "Friday 2026-12-18 14:05", "days": ["monday", "friday"]}],
    }


def test_the_calls_of_a_step_run_together_and_answer_together() -> None:
    calls = [ToolCall("1", "clock-meet", {}), ToolCall("2", "clock-meet", {})]
    model = FakeLanguageModel([calls, ["Встретились."]])
    meeting = asyncio.Barrier(2)
    assert asyncio.run(asked_in(model, meeting=meeting)) == "Встретились."
    assert model.asked[1].messages[-1] == Message(
        "user", results=[ToolResult("1", "done"), ToolResult("2", "done")]
    )


@pytest.mark.parametrize(
    ("call", "code"),
    [
        (ToolCall("1", "clock-alarm", {}), "no_alarm"),
        (ToolCall("1", "clock-nope", {}), "unknown_command"),
        (ToolCall("1", "nope", {}), "unknown_command"),
        (ToolCall("1", "clock-wait", {"minutes": "soon"}), "invalid_args"),
        (ToolCall("1", "clock-wait", "five"), "invalid_args"),
    ],
)
def test_a_failed_call_reaches_the_llm_as_its_code(call: ToolCall, code: str) -> None:
    model = FakeLanguageModel([[call], ["Ок."]])
    assert answered(model) == "Ок."
    assert model.asked[1].messages[-1] == Message(
        "user", results=[ToolResult("1", {"error": code}, failed=True)]
    )


def test_commands_run_as_the_turns_actor_at_home() -> None:
    model = FakeLanguageModel([[ToolCall("1", "clock-whose", {})], ["Ок."]])
    answered(model)
    [result] = model.asked[1].messages[-1].results
    assert result.content == {"node": "kitchen", "zone": "Europe/Vienna"}


class TimeOnly:
    """A fast path that knows only «который час»."""

    async def match(self, text: str, language: str) -> Intent | None:  # noqa: ARG002 - the port's signature
        return Intent("clock.now") if text == "который час" else None


def conversing(model: LanguageModel) -> Assistant:
    replies = Replies(Packs(), default="en", zone=VIENNA)
    commands = CommandRegistry(clock().commands.values())
    jobs = Jobs(InMemory(), replies)
    agent = Agent(model, commands, jobs, zone=lambda: VIENNA, now=lambda: NOW)
    talks = Conversations(lambda: NOW)
    return Assistant(TimeOnly(), commands, replies, jobs, agent=agent, conversations=talks)


def talk(assistant: Assistant, *turns: tuple[Actor, str]) -> list[str]:
    async def answers() -> list[str]:
        return [
            await (await assistant.answer(text, actor=actor, heard_in="ru")).text()
            for actor, text in turns
        ]

    return asyncio.run(answers())


def read_out(assistant: Assistant, text: str, *, follow_up: bool = True) -> Answer:
    """Read to its end."""

    async def answer() -> Answer:
        answer = await assistant.answer(text, actor=ANN, heard_in="ru", follow_up=follow_up)
        await answer.text()
        return answer

    return asyncio.run(answer())


def test_the_agent_hears_the_nodes_conversation_the_fast_paths_turns_too() -> None:
    model = FakeLanguageModel([["Токио: 22:05."], ["Лев Толстой."]])
    talk(conversing(model), (ANN, "который час"), (ANN, "и в Токио"), (BOB, WAR_AND_PEACE))
    time = "Home time: Thursday 2026-12-17 14:05, Europe/Vienna"
    assert model.asked[0].messages == [
        Message("user", text=f"Phrase: который час\nAnswer in: ru\n{time}"),
        Message("assistant", text="ru current_time"),
        Message("user", text=f"Phrase: и в Токио\nAnswer in: ru\n{time}"),
    ]
    assert len(model.asked[1].messages) == 1, "another node's conversation is its own"


def test_the_agents_own_replies_join_the_conversation() -> None:
    model = FakeLanguageModel([["Лев ", "Толстой."], ["Родился в 1828 году."]])
    talk(conversing(model), (ANN, WAR_AND_PEACE), (ANN, "когда он родился"))
    assert model.asked[1].messages[1] == Message("assistant", text="Лев Толстой.")


def test_an_answer_not_read_to_its_end_stays_out_of_the_conversation() -> None:
    model = FakeLanguageModel([["Лев ", "Толстой."], ["Понятия не имею."]])
    assistant = conversing(model)

    async def cut_short() -> None:
        answer = await assistant.answer(WAR_AND_PEACE, actor=ANN, heard_in="ru")
        async for _ in answer:
            break

    asyncio.run(cut_short())
    talk(assistant, (ANN, "когда он родился"))
    assert len(model.asked[1].messages) == 1


def test_a_follow_up_skips_the_fast_path_and_says_it_came_without_the_name() -> None:
    model = FakeLanguageModel([["Сейчас 14:05."]])
    assert read_out(conversing(model), "который час").said == "Сейчас 14:05."
    [asked] = model.asked
    assert asked.messages[-1].text.endswith("Europe/Vienna\nFollow-up: yes")


def test_a_follow_up_for_someone_else_says_nothing_runs_nothing_and_is_forgotten() -> None:
    model = FakeLanguageModel(
        [[ToolCall("1", "clock-wait", {"minutes": 1}), ToolCall("2", "ignore", {})], ["Ок."]]
    )
    assistant = conversing(model)
    answer = read_out(assistant, "Маша, одевайся")
    assert (answer.said, answer.ignored) == ("", True)
    talk(assistant, (ANN, "когда он родился"))
    assert len(model.asked[1].messages) == 1


@pytest.mark.parametrize(
    ("steps", "said"),
    [
        ([["Сейчас.", ToolCall("1", "ignore", {})]], "Сейчас."),
        ([[ToolCall("1", "clock-now", {})], [ToolCall("2", "ignore", {})]], ""),
    ],
)
def test_an_ignore_after_text_or_a_command_just_ends_the_turn(steps: list[Step], said: str) -> None:
    answer = read_out(conversing(FakeLanguageModel(steps)), "и в Токио")
    assert (answer.said, answer.ignored) == (said, False)


def test_a_phrase_with_the_name_is_never_ignored() -> None:
    model = FakeLanguageModel([[ToolCall("1", "ignore", {})]])
    answer = read_out(conversing(model), WAR_AND_PEACE, follow_up=False)
    assert (answer.said, answer.ignored) == ("", False)


def test_without_an_agent_a_follow_up_goes_unanswered() -> None:
    replies = Replies(Packs(), default="en", zone=VIENNA)
    commands = CommandRegistry(clock().commands.values())
    assistant = Assistant(TimeOnly(), commands, replies, Jobs(InMemory(), replies))
    assert not assistant.judges_follow_ups
    answer = read_out(assistant, "который час")
    assert (answer.said, answer.ignored) == ("", True)


def test_text_of_a_later_step_starts_a_sentence_of_its_own() -> None:
    model = FakeLanguageModel([["Ставлю.", ToolCall("1", "clock-now", {})], ["Поставил."]])
    assert answered(model) == "Ставлю. Поставил."


def test_a_turn_stops_after_four_steps(caplog: pytest.LogCaptureFixture) -> None:
    step = [ToolCall("1", "clock-now", {})]
    assert answered(FakeLanguageModel([step] * 4)) == "ru failed"
    assert "kitchen: agent failed: no answer in 4 steps" in caplog.text
    assert answered(FakeLanguageModel([["Сейчас.", *step], *[step] * 3])) == "Сейчас."


class Hangs:
    """Writes `said`, then never ends its step."""

    def __init__(self, *said: str) -> None:
        self.said = said
        self.closed = False

    async def respond(
        self,
        system: str,  # noqa: ARG002 - the port's signature
        messages: Sequence[Message],  # noqa: ARG002
        tools: Sequence[Tool],  # noqa: ARG002
    ) -> AsyncIterator[str | ToolCall | Replay]:
        try:
            for piece in self.said:
                yield piece
            await asyncio.Event().wait()
        finally:
            self.closed = True


def test_a_turn_stops_after_its_time(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(agent_module, "TURN", 0.05)
    model = Hangs()
    assert answered(model) == "ru failed"
    assert model.closed
    assert "kitchen: agent failed: no answer within 0.05 s" in caplog.text
    assert answered(Hangs("Лев ")) == "Лев "
    slow = FakeLanguageModel([[ToolCall("1", "clock-wait", {"minutes": 1})]])
    assert answered(slow) == "ru failed"
    assert "kitchen: agent failed: no answer within 0.05 s" in caplog.text


def test_only_the_agents_time_counts_not_the_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_module, "TURN", 0.1)
    model = FakeLanguageModel([["Лев ", "Николаевич ", "Толстой."]])
    assert asyncio.run(asked_in(model, pause=0.05)) == "Лев Николаевич Толстой."


def test_a_reader_that_stops_reading_stops_the_llm() -> None:
    model = Hangs("Лев ", "Толстой.")
    assert asyncio.run(asked_in(model, read=1)) == "Лев "
    assert model.closed


def test_a_failing_llm_leaves_the_text_so_far(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        assert answered(FakeLanguageModel([[RuntimeError("overloaded")]])) == "ru failed"
        assert answered(FakeLanguageModel([["Лев ", RuntimeError("overloaded")]])) == "Лев "
    assert "kitchen: agent failed: the language model failed: RuntimeError('overloaded')" in (
        caplog.text
    )


def test_the_home_time_names_a_zone_without_a_key() -> None:
    model = FakeLanguageModel([])
    replies = Replies(Packs(), default="en", zone=VIENNA)
    commands = CommandRegistry([])
    zone: tzinfo = datetime(2026, 12, 17, tzinfo=VIENNA).astimezone().tzinfo or UTC
    agent = Agent(model, commands, Jobs(InMemory(), replies), zone=lambda: zone, now=lambda: NOW)
    assert agent.message("hi", "en").endswith(f", {NOW.astimezone(zone).tzname()}")
