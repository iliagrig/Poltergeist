"""The hub's jobs in its state directory, so they survive a restart.

See docs/architecture/jobs.md.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter

from felix_hub.application.jobs import Scheduled
from felix_runtime.state import StateError, read_json, write_private

JOBS: Final = "jobs.json"

_jobs: Final = TypeAdapter(list[Scheduled])


class JobFile:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[Scheduled]:
        return read_json(self._path, _jobs) or []

    def save(self, jobs: Sequence[Scheduled]) -> None:
        try:
            write_private(self._path, _jobs.dump_json(list(jobs), indent=2).decode() + "\n")
        except OSError as error:
            raise StateError(f"{self._path}: {error.strerror}") from error
