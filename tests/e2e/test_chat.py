"""The installed `polter` command, end to end."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

POLTER = Path(sys.executable).parent / "polter"
EN_TIME = r"\d{1,2}:\d\d\N{NARROW NO-BREAK SPACE}[AP]M"


@pytest.mark.parametrize(
    ("options", "phrases", "replies"),
    [
        (
            [],
            ["what's the time now", "make me a sandwich"],
            [rf"It's {EN_TIME}\.", r"I don't understand\."],
        ),
        (
            ["--language", "ru"],
            ["подскажи, который час", "таймер на час"],
            [r"Сейчас \d\d:\d\d\.", r"Не понимаю\."],  # noqa: RUF001 - Russian
        ),
    ],
)
def test_polter_chat_answers_each_line(
    options: list[str], phrases: list[str], replies: list[str]
) -> None:
    chat = subprocess.run(
        [POLTER, "chat", *options],
        input="\n\n".join(phrases) + "\n",
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=120,  # the first run downloads the model
    )
    assert re.fullmatch("\n".join(replies) + "\n", chat.stdout)
    assert chat.stderr == ""
