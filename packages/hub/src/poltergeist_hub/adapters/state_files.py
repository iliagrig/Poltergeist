"""Who may connect, as JSON files in the hub's state directory: `polter invite` and
`polter nodes`, run beside the hub, change them too. See docs/architecture/node.md#joining."""

import fcntl
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter

from poltergeist_hub.application.access import JoinedNode, Records
from poltergeist_runtime.state import StateError, read_json, write_private

NODES: Final = "nodes.json"
INVITES: Final = "invites.json"
LOCK: Final = ".lock"

_nodes: Final = TypeAdapter(dict[str, JoinedNode])
_invites: Final = TypeAdapter(dict[str, datetime])


class StateFiles:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def read(self) -> Records:
        return Records(
            nodes=read_json(self._directory / NODES, _nodes) or {},
            invites=read_json(self._directory / INVITES, _invites) or {},
        )

    @contextmanager
    def change(self) -> Iterator[Records]:
        with self._locked():
            records = self.read()
            yield records
            self._write(NODES, _nodes.dump_json(records.nodes, indent=2))
            self._write(INVITES, _invites.dump_json(records.invites, indent=2))

    @contextmanager
    def _locked(self) -> Iterator[None]:
        try:
            self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock = (self._directory / LOCK).open("a")
        except OSError as error:
            raise StateError(f"{self._directory}: {error.strerror}") from error
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # released as the file closes
            yield

    def _write(self, name: str, data: bytes) -> None:
        path = self._directory / name
        try:
            write_private(path, data.decode() + "\n")
        except OSError as error:
            raise StateError(f"{path}: {error.strerror}") from error
