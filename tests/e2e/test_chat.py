"""The installed `polter` command, end to end."""

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

POLTER = Path(sys.executable).parent / "polter"
EN_TIME = r"\d{1,2}:\d\d\N{NARROW NO-BREAK SPACE}[AP]M"


def polter(
    home: Path, *args: str, phrases: list[str] | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """Runs in `home`, so the user's config file and .env stay out."""
    return subprocess.run(
        [POLTER, *args],
        input="\n\n".join(phrases or []) + "\n",
        capture_output=True,
        encoding="utf-8",
        check=check,
        timeout=120,  # the first run downloads the model
        cwd=home,
        env=os.environ | {"XDG_CONFIG_HOME": str(home)},
    )


def test_polter_answers_each_line_in_its_language(tmp_path: Path) -> None:
    phrases = {
        "what's the time now": rf"It's {EN_TIME}\.",
        "make me a sandwich": r"I don't understand\.",
        "подскажи, который час": r"Сейчас \d\d:\d\d\.",
        "таймер на час": r"Не понимаю\.",  # noqa: RUF001 - Russian
        "включи Imagine Dragons": r"Не понимаю\.",  # noqa: RUF001 - Russian
    }
    chat = polter(tmp_path, "chat", phrases=list(phrases))
    assert re.fullmatch("\n".join(phrases.values()) + "\n", chat.stdout)
    assert chat.stderr == ""


def test_without_detection_the_file_sets_the_language(tmp_path: Path) -> None:
    zone = ZoneInfo("Pacific/Kiritimati")  # UTC+14: unlikely to be the machine's zone
    config = tmp_path / "config.toml"
    config.write_text(
        '[hub]\nlanguage = "ru"\ntimezone = "Pacific/Kiritimati"\n'
        "[plugins.lingua]\nenabled = false\n"
    )
    before = datetime.now(zone)
    chat = polter(tmp_path, "--config", str(config), "chat", phrases=["what's the time now"])
    after = datetime.now(zone)
    assert chat.stdout in {f"Сейчас {time:%H:%M}.\n" for time in (before, after)}


def test_a_typo_stops_polter_with_the_setting(tmp_path: Path) -> None:
    config = tmp_path / "poltergeist" / "config.toml"
    config.parent.mkdir()
    config.write_text('[hub]\nlanuage = "ru"\n')
    chat = polter(tmp_path, "chat", check=False)
    assert (chat.returncode, chat.stderr) == (
        1,
        f"polter: {config}: hub.lanuage: unknown setting\n",
    )
