from datetime import UTC, datetime, timedelta

from felix_hub.application.conversation import KEEP, TURNS, Conversations, Exchange

START = datetime(2026, 12, 17, 13, 5, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


def test_a_node_starts_without_a_conversation() -> None:
    assert Conversations().of("kitchen") == ()


def test_a_conversation_keeps_its_turns_oldest_first_for_its_node_only() -> None:
    clock = Clock()
    talks = Conversations(clock)
    talks.add("kitchen", "какая погода в Париже", "ru", "Париж: 5 градусов.")
    clock.now += timedelta(seconds=30)
    talks.add("kitchen", "и в Лондоне", "ru", "Лондон: 7 градусов.")
    assert talks.of("kitchen") == (
        Exchange("какая погода в Париже", "ru", START, "Париж: 5 градусов."),
        Exchange("и в Лондоне", "ru", START + timedelta(seconds=30), "Лондон: 7 градусов."),
    )
    assert talks.of("bedroom") == ()


def test_a_conversation_ends_10_minutes_after_its_last_turn() -> None:
    clock = Clock()
    talks = Conversations(clock)
    talks.add("kitchen", "который час", "ru", "Сейчас 14:05.")
    clock.now += KEEP - timedelta(seconds=1)
    talks.add("kitchen", "и в Токио", "ru", "Токио: 22:05.")
    clock.now += KEEP
    assert len(talks.of("kitchen")) == 2
    clock.now += timedelta(seconds=1)
    assert talks.of("kitchen") == ()
    talks.add("kitchen", "какое сегодня число", "ru", "Сегодня 17 декабря.")
    assert [turn.phrase for turn in talks.of("kitchen")] == ["какое сегодня число"]


def test_a_conversation_keeps_its_last_20_turns() -> None:
    talks = Conversations(Clock())
    for n in range(TURNS + 5):
        talks.add("kitchen", f"phrase {n}", "en", f"reply {n}")
    turns = talks.of("kitchen")
    assert len(turns) == TURNS
    assert turns[0].phrase == "phrase 5"


def test_a_turn_without_a_reply_isnt_kept() -> None:
    talks = Conversations(Clock())
    talks.add("kitchen", "который час", "ru", " ")
    assert talks.of("kitchen") == ()
