import asyncio
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import JsonValue

import felix_skill_alarms
from felix_sdk import WEEKDAYS, CommandError
from felix_sdk.testing import FakeContext
from felix_skill_alarms import NO_ZONE, TOO_FAR, AlarmsConfig, Ring, plugin

VIENNA = ZoneInfo("Europe/Vienna")
THURSDAY_3PM = datetime(2026, 12, 17, 15, tzinfo=VIENNA)
WORKDAYS: list[JsonValue] = ["monday", "tuesday", "wednesday", "thursday", "friday"]


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> list[datetime]:
    """The home's now, which a test may move: `clock[0] = …`."""
    now = [THURSDAY_3PM]

    def at_home(zone: ZoneInfo) -> datetime:
        return now[0].astimezone(zone)

    monkeypatch.setattr(felix_skill_alarms, "_now", at_home)
    return now


def home() -> FakeContext:
    return FakeContext(zone=VIENNA)


def run(
    command: str, ctx: FakeContext, args: JsonValue, config: AlarmsConfig | None = None
) -> JsonValue:
    handlers = {**plugin.commands, **plugin.job_handlers}
    return asyncio.run(handlers[command].configured(config or AlarmsConfig()).run(ctx, args))


def rings(ctx: FakeContext) -> list[tuple[datetime, Ring]]:
    return [(job.at.astimezone(VIENNA), Ring.model_validate(job.args)) for job in ctx.jobs.jobs]


@pytest.mark.parametrize(
    ("now", "args", "at"),
    [
        (THURSDAY_3PM, {"time": "07:00:00"}, datetime(2026, 12, 18, 7, tzinfo=VIENNA)),
        (THURSDAY_3PM, {"time": "19:30:00"}, datetime(2026, 12, 17, 19, 30, tzinfo=VIENNA)),
        (
            THURSDAY_3PM,
            {"time": "07:00:00", "twelve_hour": True},
            datetime(2026, 12, 17, 19, tzinfo=VIENNA),
        ),
        (
            THURSDAY_3PM.replace(hour=23),
            {"time": "07:00:00", "twelve_hour": True},
            datetime(2026, 12, 18, 7, tzinfo=VIENNA),
        ),
        (
            THURSDAY_3PM,
            {"time": "08:30:00", "day": "2026-12-25"},
            datetime(2026, 12, 25, 8, 30, tzinfo=VIENNA),
        ),
        (
            THURSDAY_3PM,
            {"time": "07:00:00", "twelve_hour": True, "day": "2026-12-17"},
            datetime(2026, 12, 17, 19, tzinfo=VIENNA),
        ),
    ],
)
def test_an_alarm_rings_at_the_soonest_time_said(
    clock: list[datetime], now: datetime, args: JsonValue, at: datetime
) -> None:
    clock[0] = now
    ctx = home()
    assert run("alarms.set", ctx, args) == {
        "kind": "alarm_set",
        "at": at.isoformat(),
        "days": [],
    }
    assert rings(ctx) == [(at, Ring(time=at.time()))]


def test_an_alarm_for_a_time_gone_today_is_not_set() -> None:
    ctx = home()
    result = run("alarms.set", ctx, {"time": "07:00:00", "day": "2026-12-17"})
    assert result == {"kind": "alarm_in_past", "at": "2026-12-17T07:00:00+01:00"}
    assert ctx.jobs.jobs == []


def test_an_alarm_is_set_at_most_a_year_ahead() -> None:
    with pytest.raises(CommandError) as error:
        run("alarms.set", home(), {"time": "07:00:00", "day": "2027-12-19"})
    assert error.value.code == TOO_FAR


def test_an_alarm_needs_the_homes_iana_zone() -> None:
    with pytest.raises(CommandError, match=r"hub\.timezone") as error:
        run("alarms.set", FakeContext(zone=UTC), {"time": "07:00:00"})
    assert error.value.code == NO_ZONE


@pytest.mark.parametrize(
    ("now", "at"),
    [
        (THURSDAY_3PM, datetime(2026, 12, 18, 6, 30, tzinfo=VIENNA)),
        (THURSDAY_3PM.replace(hour=6), datetime(2026, 12, 17, 6, 30, tzinfo=VIENNA)),
        (THURSDAY_3PM + timedelta(days=1), datetime(2026, 12, 21, 6, 30, tzinfo=VIENNA)),
    ],
)
def test_a_repeating_alarm_first_rings_on_its_next_day(
    clock: list[datetime], now: datetime, at: datetime
) -> None:
    clock[0] = now
    ctx = home()
    result = run("alarms.set", ctx, {"time": "06:30:00", "days": WORKDAYS})
    assert result == {"kind": "alarm_set", "at": at.isoformat(), "days": WORKDAYS}
    assert rings(ctx) == [(at, Ring(time=time(6, 30), days=frozenset(WEEKDAYS[:5])))]


@pytest.mark.parametrize("elsewhere", [True, False])
def test_an_alarm_rings_elsewhere_as_configured(elsewhere: bool) -> None:
    ctx = home()
    run("alarms.set", ctx, {"time": "07:00:00"}, AlarmsConfig(elsewhere=elsewhere))
    assert [job.elsewhere for job in ctx.jobs.jobs] == [elsewhere]


def test_a_ring_says_its_time_and_sets_no_other(clock: list[datetime]) -> None:
    clock[0] = datetime(2026, 12, 18, 7, tzinfo=VIENNA)
    ctx = home()
    result = run("alarms.ring", ctx, {"time": "07:00:00", "days": []})
    assert result == {"kind": "alarm_ringing", "at": "2026-12-18T07:00:00+01:00"}
    assert ctx.jobs.jobs == []


@pytest.mark.parametrize(
    ("now", "then"),
    [
        (  # Friday: next Monday
            datetime(2026, 12, 18, 6, 30, tzinfo=VIENNA),
            datetime(2026, 12, 21, 6, 30, tzinfo=VIENNA),
        ),
        (  # over the switch to summer time
            datetime(2027, 3, 26, 6, 30, tzinfo=VIENNA),
            datetime(2027, 3, 29, 4, 30, tzinfo=UTC),
        ),
        (  # and back
            datetime(2027, 10, 29, 6, 30, tzinfo=VIENNA),
            datetime(2027, 11, 1, 5, 30, tzinfo=UTC),
        ),
    ],
)
def test_a_repeating_alarm_sets_its_next_ring_at_the_homes_time(
    clock: list[datetime], now: datetime, then: datetime
) -> None:
    clock[0] = now
    ctx = home()
    run("alarms.ring", ctx, {"time": "06:30:00", "days": WORKDAYS})
    [(at, ring)] = rings(ctx)
    assert (at, at.time()) == (then, time(6, 30))
    assert ring == Ring(time=time(6, 30), days=frozenset(WEEKDAYS[:5]))


def test_a_time_the_switch_skips_rings_after_it(clock: list[datetime]) -> None:
    clock[0] = datetime(2027, 3, 27, 22, tzinfo=VIENNA)
    ctx = home()
    run("alarms.set", ctx, {"time": "02:30:00"})
    [job] = ctx.jobs.jobs
    at = job.at.astimezone(UTC)  # as the hub keeps it: 02:30 itself compares unequal to any
    assert (at, at.astimezone(VIENNA).time()) == (
        datetime(2027, 3, 28, 1, 30, tzinfo=UTC),
        time(3, 30),
    )


def set_at(*alarms: JsonValue) -> FakeContext:
    ctx = home()
    for alarm in alarms:
        run("alarms.set", ctx, alarm)
    return ctx


def test_alarms_are_listed_soonest_first() -> None:
    ctx = set_at({"time": "07:00:00"}, {"time": "06:30:00", "days": WORKDAYS})
    assert run("alarms.list", ctx, None) == {
        "kind": "alarms",
        "alarms": [
            {"at": "2026-12-18T06:30:00+01:00", "days": WORKDAYS},
            {"at": "2026-12-18T07:00:00+01:00", "days": []},
        ],
    }


def test_no_alarms_are_listed_as_none() -> None:
    assert run("alarms.list", home(), None) == {"kind": "no_alarms"}


ONCE: JsonValue = {"time": "07:00:00"}
WEEKLY: JsonValue = {"time": "07:00:00", "days": WORKDAYS}
EVENING: JsonValue = {"time": "19:00:00"}


@pytest.mark.parametrize(
    ("alarms", "args", "reply", "left"),
    [
        ([ONCE], {}, {"kind": "alarm_cancelled", "at": "2026-12-18T07:00:00+01:00", "days": []}, 0),
        ([ONCE, EVENING], {}, {"kind": "which_alarm"}, 2),
        ([], {}, {"kind": "no_alarms"}, 0),
        ([], {"time": "07:00:00"}, {"kind": "no_alarms"}, 0),
        (
            [ONCE, EVENING],
            {"time": "07:00:00"},
            {"kind": "alarm_cancelled", "at": "2026-12-18T07:00:00+01:00", "days": []},
            1,
        ),
        (
            [ONCE, EVENING],
            {"time": "19:00:00"},
            {"kind": "alarm_cancelled", "at": "2026-12-17T19:00:00+01:00", "days": []},
            1,
        ),
        (
            [EVENING],
            {"time": "07:00:00", "twelve_hour": True},
            {"kind": "alarm_cancelled", "at": "2026-12-17T19:00:00+01:00", "days": []},
            0,
        ),
        ([EVENING], {"time": "07:00:00"}, {"kind": "no_such_alarm", "time": "07:00:00"}, 1),
        (
            [WEEKLY, ONCE],
            {"time": "07:00:00"},
            {
                "kind": "soonest_alarm_cancelled",
                "at": "2026-12-18T07:00:00+01:00",
                "days": WORKDAYS,
            },
            1,
        ),
    ],
)
def test_cancel_cancels_the_alarm_meant_or_says_why_not(
    alarms: list[JsonValue], args: JsonValue, reply: JsonValue, left: int
) -> None:
    ctx = set_at(*alarms)
    assert run("alarms.cancel", ctx, args) == reply
    assert len(ctx.jobs.jobs) == left
