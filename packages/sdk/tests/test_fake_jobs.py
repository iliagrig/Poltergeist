import asyncio
from datetime import UTC, datetime, timedelta

from felix_protocol import TimerElapsed
from felix_sdk.testing import FakeContext

ENDED = TimerElapsed(duration=timedelta(minutes=5))
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


def test_fake_jobs_keep_what_a_command_schedules_soonest_first() -> None:
    jobs = FakeContext().jobs

    async def schedule() -> tuple[list[datetime], bool, bool]:
        later = await jobs.schedule(NOW + timedelta(hours=1), announce=ENDED)
        await jobs.schedule(NOW, announce=ENDED)
        seen = [job.at for job in await jobs.scheduled()]
        return seen, await jobs.cancel(later), await jobs.cancel(later)

    assert asyncio.run(schedule()) == ([NOW, NOW + timedelta(hours=1)], True, False)
    assert [job.announce for job in jobs.jobs] == [ENDED.model_dump(mode="json")]
