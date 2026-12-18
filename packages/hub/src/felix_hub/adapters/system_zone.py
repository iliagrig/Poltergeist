"""The system's IANA zone, for a hub without `hub.timezone`. See docs/architecture/config.md."""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LOCALTIME: Final = Path("/etc/localtime")
TIMEZONE: Final = Path("/etc/timezone")
"""Debian's, where `/etc/localtime` may be a copy rather than a link."""


def system_zone(
    environ: Mapping[str, str] = os.environ,
    localtime: Path = LOCALTIME,
    timezone: Path = TIMEZONE,
) -> ZoneInfo | None:
    """The zone `TZ` names, else the one `localtime` links to, else `timezone`'s. None if none
    does: then only the system's offset is known, such as CET, which DST doesn't move."""
    key = _system_key(environ, localtime, timezone)
    if not key:
        return None
    try:
        return ZoneInfo(key)
    except ZoneInfoNotFoundError, ValueError:
        return None


def _system_key(environ: Mapping[str, str], localtime: Path, timezone: Path) -> str | None:
    """As the C library picks: `TZ` wins, even if it names no zone, such as `CET-1CEST`."""
    if said := environ.get("TZ", "").removeprefix(":"):  # POSIX allows ":Europe/Vienna"
        return _key(Path(said)) or said
    try:
        # One link only: macOS links /etc/localtime into a zoneinfo directory that is a link too.
        if key := _key(localtime.readlink()):
            return key
    except OSError:
        pass
    try:
        return timezone.read_text("utf-8").strip()
    except OSError:
        return None


def _key(path: Path) -> str | None:
    """`Europe/Vienna` from a path into a zoneinfo directory."""
    parts = path.parts
    if "zoneinfo" not in parts:
        return None
    return "/".join(parts[parts.index("zoneinfo") + 1 :]).removeprefix("posix/") or None
