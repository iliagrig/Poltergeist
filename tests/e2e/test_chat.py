"""The installed `polter` command, end to end."""

import re
import subprocess
import sys
from pathlib import Path

POLTER = Path(sys.executable).parent / "polter"


def test_polter_chat_answers_each_line() -> None:
    chat = subprocess.run(
        [POLTER, "chat"],
        input="what time is it\n\nmake me a sandwich\n",
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    time = r"\d{1,2}:\d\d\N{NARROW NO-BREAK SPACE}[AP]M"
    assert re.fullmatch(rf"It's {time}\.\nI don't understand\.\n", chat.stdout)
    assert chat.stderr == ""
