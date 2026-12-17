from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from felix_hub.adapters.fluent_packs import (
    DATE_WITH_YEAR,
    EXPRESSION_MESSAGES,
    UNIT_MESSAGES,
    FluentPacks,
)
from felix_hub.application.replies import HUB_MESSAGES, KINDS, Replies
from felix_protocol import (
    REPLY_KINDS,
    Calculated,
    CannotCalculate,
    CurrentTime,
    DaysUntil,
    NoSuchTimer,
    NoTimers,
    Reply,
    SoonestTimerCancelled,
    Succeeded,
    TimeIn,
    TimerCancelled,
    TimerElapsed,
    TimersLeft,
    TimerStarted,
    WeekdayOf,
    WhichTimer,
)

THURSDAY = date(2026, 12, 17)
PACKS = FluentPacks(files("felix_hub") / "language", today=lambda: THURSDAY)
VIENNA_WINTER = timezone(timedelta(hours=1))
SAMPLES: dict[type[Reply], Reply] = {
    CurrentTime: CurrentTime(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC)),
    TimeIn: TimeIn(time=datetime(2026, 12, 13, 13, 5, tzinfo=UTC), zone=ZoneInfo("Asia/Tokyo")),
    WeekdayOf: WeekdayOf(date=date(2027, 5, 9)),
    DaysUntil: DaysUntil(date=date(2027, 5, 9), days=143),
    Calculated: Calculated(expression="25 + 17", result=Decimal(42)),
    CannotCalculate: CannotCalculate(reason="division_by_zero"),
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
    assert PACKS.messages(language) == (
        HUB_MESSAGES
        | KINDS.keys()
        | UNIT_MESSAGES
        | {DATE_WITH_YEAR}
        | set(EXPRESSION_MESSAGES.values())
    )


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
    ("zone", "ru", "en"),
    [
        ("Asia/Tokyo", "Токио: 22:05.", "It's 10:05\N{NARROW NO-BREAK SPACE}PM in Tokyo."),
        (
            "America/New_York",
            "Нью-Йорк: 08:05.",
            "It's 8:05\N{NARROW NO-BREAK SPACE}AM in New York.",
        ),
        ("Asia/Kolkata", "Калькутта: 18:35.", "It's 6:35\N{NARROW NO-BREAK SPACE}PM in Kolkata."),
    ],
)
def test_a_citys_time_is_said_there_not_at_home(zone: str, ru: str, en: str) -> None:
    replies = Replies(PACKS, default="en", zone=VIENNA_WINTER)
    reply = TimeIn(time=datetime(2026, 12, 17, 13, 5, tzinfo=UTC), zone=ZoneInfo(zone))
    result = Succeeded(result=reply.model_dump(mode="json"))
    assert (replies.outcome(result, "ru"), replies.outcome(result, "en")) == (ru, en)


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


@pytest.mark.parametrize(
    ("reply", "ru", "en"),
    [
        (
            WeekdayOf(date=THURSDAY),
            "Сегодня четверг, 17 декабря.",
            "Today is Thursday, December 17.",
        ),
        (
            WeekdayOf(date=date(2027, 5, 9)),
            "9 мая будет воскресенье.",
            "May 9 is a Sunday.",
        ),
        (
            WeekdayOf(date=date(2026, 12, 16)),
            "16 декабря была среда.",
            "December 16 was a Wednesday.",
        ),
        (
            WeekdayOf(date=date(2026, 1, 1)),
            "1 января 2026 года был четверг.",
            "January 1, 2026 was a Thursday.",
        ),
        (DaysUntil(date=date(2027, 5, 9), days=143), "До 9 мая 143 дня.", "143 days until May 9."),
        (
            DaysUntil(date=date(2026, 12, 18), days=1),
            "До 18 декабря 1 день.",
            "1 day until December 18.",
        ),
        (DaysUntil(date=THURSDAY, days=0), "Это сегодня.", "That's today."),
        (
            DaysUntil(date=date(2026, 12, 12), days=5),
            "С 12 декабря прошло 5 дней.",  # noqa: RUF001 - Russian
            "December 12 was 5 days ago.",
        ),
    ],
)
def test_a_date_is_said_in_its_tense(reply: Reply, ru: str, en: str) -> None:
    replies = Replies(PACKS, default="en", zone=UTC)
    result = Succeeded(result=reply.model_dump(mode="json"))
    assert (replies.outcome(result, "ru"), replies.outcome(result, "en")) == (ru, en)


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


@pytest.mark.parametrize(
    ("reply", "ru", "en"),
    [
        (
            Calculated(expression="25 + 17", result=Decimal(42)),
            "25 плюс 17 — 42.",
            "25 plus 17 is 42.",
        ),
        (
            Calculated(expression="100 / 3", result=Decimal("33.33"), approximate=True),
            "100 разделить на 3 — примерно 33,33.",
            "100 divided by 3 is about 33.33.",
        ),
        (
            Calculated(expression="1 / 300", result=Decimal("0.0033"), approximate=True),
            "1 разделить на 300 — примерно 0,0033.",
            "1 divided by 300 is about 0.0033.",
        ),
        (
            Calculated(expression="percent_of(15, 200)", result=Decimal(30)),
            "15% от 200 — 30.",
            "15% of 200 is 30.",
        ),
        (
            Calculated(expression="sqrt(144)", result=Decimal(12)),
            "Корень из 144 — 12.",
            "The square root of 144 is 12.",
        ),
        (
            Calculated(expression="2.5 * 4 - 2 ** 3", result=Decimal(2)),
            "2,5 умножить на 4 минус 2 в степени 3 — 2.",
            "2.5 times 4 minus 2 to the power of 3 is 2.",
        ),
        (
            Calculated(expression="-5 + 3", result=Decimal(-2)),
            "Минус 5 плюс 3 — -2.",
            "Minus 5 plus 3 is -2.",
        ),
        (
            Calculated(expression="1000000 / 4", result=Decimal(250000)),
            "1 000 000 разделить на 4 — 250 000.".replace(" 000", "\N{NO-BREAK SPACE}000"),
            "1,000,000 divided by 4 is 250,000.",
        ),
        (
            CannotCalculate(reason="division_by_zero"),
            "На ноль делить нельзя.",  # noqa: RUF001 - Russian
            "You can't divide by zero.",
        ),
        (CannotCalculate(reason="too_big"), "Слишком большое число.", "That number is too big."),
        (
            CannotCalculate(reason="not_real"),
            "В действительных числах ответа нет.",  # noqa: RUF001 - Russian
            "There's no real answer.",
        ),
    ],
)
def test_a_calculation_is_said_with_its_expression(reply: Reply, ru: str, en: str) -> None:
    replies = Replies(PACKS, default="en", zone=UTC)
    result = Succeeded(result=reply.model_dump(mode="json"))
    assert (replies.outcome(result, "ru"), replies.outcome(result, "en")) == (ru, en)
