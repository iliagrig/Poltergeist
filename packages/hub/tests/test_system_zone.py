from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from felix_hub.adapters.system_zone import system_zone


def linked(tmp_path: Path, target: str) -> Path:
    localtime = tmp_path / "localtime"
    localtime.symlink_to(target)
    return localtime


@pytest.mark.parametrize(
    "target",
    [
        "/usr/share/zoneinfo/Europe/Vienna",  # Linux
        "/var/db/timezone/zoneinfo/Europe/Vienna",  # macOS
        "../usr/share/zoneinfo/Europe/Vienna",
        "/usr/share/zoneinfo/posix/Europe/Vienna",
    ],
)
def test_the_zone_is_the_one_localtime_links_to(tmp_path: Path, target: str) -> None:
    localtime = linked(tmp_path, target)
    assert system_zone({}, localtime, tmp_path / "none") == ZoneInfo("Europe/Vienna")


@pytest.mark.parametrize("tz", ["Asia/Tokyo", ":Asia/Tokyo", ":/usr/share/zoneinfo/Asia/Tokyo"])
def test_tz_wins(tmp_path: Path, tz: str) -> None:
    localtime = linked(tmp_path, "/usr/share/zoneinfo/Europe/Vienna")
    assert system_zone({"TZ": tz}, localtime, tmp_path / "none") == ZoneInfo("Asia/Tokyo")


def test_tz_naming_no_zone_leaves_only_an_offset(tmp_path: Path) -> None:
    localtime = linked(tmp_path, "/usr/share/zoneinfo/Europe/Vienna")
    assert system_zone({"TZ": "CET-1CEST"}, localtime, tmp_path / "none") is None


def test_a_copied_localtime_falls_back_to_debians_file(tmp_path: Path) -> None:
    localtime = tmp_path / "localtime"
    localtime.write_bytes(b"TZif")
    timezone = tmp_path / "timezone"
    timezone.write_text("Europe/Vienna\n", "utf-8")
    assert system_zone({}, localtime, timezone) == ZoneInfo("Europe/Vienna")


def test_without_a_name_there_is_no_zone(tmp_path: Path) -> None:
    localtime = tmp_path / "localtime"
    localtime.write_bytes(b"TZif")
    assert system_zone({}, localtime, tmp_path / "none") is None
