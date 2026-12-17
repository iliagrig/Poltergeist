"""Fakes for testing plugins without a hub."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo

from felix_protocol import Actor, Reply
from felix_sdk.jobs import Job


@dataclass
class FakeJobs:
    """Keeps jobs in memory and never says them."""

    jobs: list[Job] = field(default_factory=list)

    async def schedule(self, at: datetime, *, announce: Reply) -> Job:
        job = Job(id=str(len(self.jobs) + 1), at=at, announce=announce.model_dump(mode="json"))
        self.jobs.append(job)
        return job

    async def scheduled(self) -> list[Job]:
        return sorted(self.jobs, key=lambda job: job.at)

    async def cancel(self, job: Job) -> bool:
        if job not in self.jobs:
            return False
        self.jobs.remove(job)
        return True


@dataclass(frozen=True)
class FakeContext:
    actor: Actor = field(default_factory=lambda: Actor(node="test"))
    jobs: FakeJobs = field(default_factory=FakeJobs)
    zone: tzinfo = UTC
