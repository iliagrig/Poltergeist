"""What a role keeps across restarts, such as how a node reaches its hub.

See docs/architecture/node.md#joining.
"""

import contextlib
import os
import tempfile
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ValidationError

LOCAL_HUB: Final = "local-hub.json"
"""Written by the hub at each start, for nodes on its machine."""


class StateError(Exception):
    """A state file is unreadable; the message names it."""


class HubKey(BaseModel, frozen=True):
    """Where a hub is, and the token it takes from a node."""

    url: str
    token: str


def directory() -> Path:
    """`$XDG_STATE_HOME/poltergeist`, `~/.local/state/poltergeist` by default."""
    home = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(home) / "poltergeist"


def read_key(path: Path) -> HubKey | None:
    """The key in the file; None if there's none."""
    try:
        return HubKey.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except ValidationError as error:
        [first, *_] = error.errors()
        where = "".join(f"{part}: " for part in first["loc"])
        raise StateError(f"{path}: {where}{first['msg'][:1].lower()}{first['msg'][1:]}") from None


def write_private(path: Path, text: str) -> None:
    """Readable by this user only, and whole or not at all: a reader never sees half a file."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        Path(temporary).replace(path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            Path(temporary).unlink()
        raise


def write_key(path: Path, key: HubKey) -> None:
    write_private(path, key.model_dump_json(indent=2) + "\n")
