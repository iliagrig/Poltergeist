from datetime import UTC, datetime, timedelta, timezone
from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.fluent_packs import UNIT_MESSAGES, FluentPacks
from felix_hub.application.replies import HUB_MESSAGES, KINDS, Replies
from felix_protocol import (
    REPLY_KINDS,
    CurrentTime,
    NoSuchTimer,
    NoTimers,
    Reply,
    SoonestTimerCancelled,
    Succeeded,
    TimerCancelled,
    TimerElapsed,
    TimersLeft,
    TimerStarted,
    WhichTimer,
)

PACKS = FluentPacks(files("felix_hub") / "language")
VIENNA_WINTER = timezone(timedelta(hours=1))
SAMPLES: dict[type[Reply], Reply] = {
    CurrentTime: CurrentTime(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC)),
    TimerStarted: TimerStarted(duration=timedelta(minutes=5)),
    TimerElapsed: TimerElapsed(duration=timedelta(minutes=5)),
    TimersLeft: TimersLeft(left=[timedelta(minutes=4, seconds=52)]),
    NoTimers: NoTimers(),
    TimerCancelled: TimerCancelled(duration=timedelta(minutes=5)),
    SoonestTimerCancelled: SoonestTimerCancelled(duration=timedelta(minutes=5)),
    NoSuchTimer: NoSuchTimer(duration=timedelta(minutes=10)),
    WhichTimer: WhichTimer(),
}


def test_felix_speaks_english_and_russian() -> None:
    assert PACKS.languages == {"en", "ru"}


@pytest.mark.parametrize("language", sorted(PACKS.languages))
def test_every_pack_has_every_message(language: str) -> None:
    assert PACKS.messages(language) == HUB_MESSAGES | KINDS.keys() | UNIT_MESSAGES


@pytest.mark.parametrize("language", sorted(PACKS.languages))
@pytest.mark.parametrize("kind", REPLY_KINDS)
def test_every_kind_renders_in_every_language(language: str, kind: type[Reply]) -> None:
    assert SAMPLES.keys() == set(REPLY_KINDS)
    replies = Replies(PACKS, default="en", zone=UTC)
    assert replies.outcome(Succeeded(result=SAMPLES[kind].model_dump(mode="json")), language)


@pytest.mark.parametrize(
    ("language", "said"), [("en", "It's 2:05\N{NARROW NO-BREAK SPACE}PM."), ("ru", "Сейчас 14:05.")]
)
def test_time_is_said_the_locales_way(language: str, said: str) -> None:
    time = datetime(2026, 12, 13, 14, 5, tzinfo=VIENNA_WINTER)
    assert PACKS.say(language, "current_time", {"time": time}) == said


@pytest.mark.parametrize(
    ("duration", "started", "elapsed"),
    [
        (timedelta(minutes=1), "Засекаю 1 минуту.", "Таймер на 1 минуту закончился."),
        (timedelta(minutes=21), "Засекаю 21 минуту.", "Таймер на 21 минуту закончился."),
        (timedelta(minutes=2, seconds=30), "Засекаю 2 минуты 30 секунд.", None),
        (timedelta(hours=1, minutes=30), "Засекаю 1 час 30 минут.", None),
        (timedelta(hours=24), "Засекаю 24 часа.", None),
        (timedelta(seconds=1, milliseconds=400), "Засекаю 1 секунду.", None),
    ],
)
def test_a_duration_is_said_in_the_case_the_message_asks_for(
    duration: timedelta, started: str, elapsed: str | None
) -> None:
    assert PACKS.say("ru", "timer_started", {"duration": duration}) == started
    if elapsed:
        assert PACKS.say("ru", "timer_elapsed", {"duration": duration}) == elapsed


@pytest.mark.parametrize(
    ("duration", "said"),
    [
        (timedelta(minutes=1), "Timer set for 1 minute."),
        (timedelta(hours=1, minutes=30), "Timer set for 1 hour 30 minutes."),
        (timedelta(0), "Timer set for 0 seconds."),
    ],
)
def test_units_join_the_locales_way(duration: timedelta, said: str) -> None:
    assert PACKS.say("en", "timer_started", {"duration": duration}) == said


@pytest.mark.parametrize(
    ("reply", "said"),
    [
        (TimerCancelled(duration=timedelta(minutes=1)), "Отменил таймер на 1 минуту."),
        (
            SoonestTimerCancelled(duration=timedelta(minutes=5)),
            "Отменил ближайший таймер на 5 минут.",
        ),
        (NoSuchTimer(duration=timedelta(minutes=21)), "Таймера на 21 минуту нет."),
    ],
)
def test_a_cancelled_timer_is_said_in_the_accusative(reply: Reply, said: str) -> None:
    replies = Replies(PACKS, default="en", zone=UTC)
    assert replies.outcome(Succeeded(result=reply.model_dump(mode="json")), "ru") == said


@pytest.mark.parametrize(
    ("language", "said"),
    [
        ("en", "4 minutes 52 seconds and 12 minutes left."),
        ("ru", "Ещё 4 минуты 52 секунды и 12 минут."),
    ],
)
def test_durations_are_said_as_a_list(language: str, said: str) -> None:
    left = [timedelta(minutes=4, seconds=52), timedelta(minutes=12)]
    replies = Replies(PACKS, default="en", zone=UTC)
    result = TimersLeft(left=left).model_dump(mode="json")
    assert replies.outcome(Succeeded(result=result), language) == said


def test_only_a_duration_can_be_said_as_one() -> None:
    with pytest.raises(ExceptionGroup, match="timer_started"):
        PACKS.say("en", "timer_started", {"duration": "PT5M"})


def test_a_missing_value_is_an_error_not_a_guess() -> None:
    with pytest.raises(ExceptionGroup, match="current_time"):
        PACKS.say("en", "current_time", {})


def test_a_broken_pack_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "en.ftl").write_text("done = {\n")
    with pytest.raises(ValueError, match=r"en\.ftl"):
        FluentPacks(tmp_path)
