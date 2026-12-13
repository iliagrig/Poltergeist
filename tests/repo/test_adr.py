"""Decision records follow docs/adr/README.md."""

import re
from pathlib import Path

import pytest

ADR = Path(__file__).parents[2] / "docs" / "adr"
RECORDS = sorted(ADR.glob("[0-9][0-9][0-9][0-9]-*.md"))
HEADING = re.compile(r"# (?P<number>\d{4})\. (?P<title>.+)")
STATUS = re.compile(r"^- \*\*Status:\*\* (?P<status>.+)$", re.MULTILINE)
VALID_STATUS = re.compile(
    r"Proposed|Accepted|Deprecated|Superseded by \[\d{4}\]\(\d{4}-[a-z0-9-]+\.md\)"
)
INDEX_ROW = re.compile(
    r"^\| \[(?P<number>\d{4})\]\((?P<file>[^)]+)\) \| (?P<title>.+?) \| (?P<status>.+?) \|$",
    re.MULTILINE,
)

each_record = pytest.mark.parametrize("record", RECORDS, ids=lambda r: r.stem)


def summary(record: Path) -> tuple[str, str, str]:
    text = record.read_text()
    heading = HEADING.fullmatch(text.splitlines()[0])
    status = STATUS.search(text)
    assert heading, f"{record.name}: first line must be '# NNNN. Title'"
    assert status, f"{record.name}: missing '- **Status:** …'"
    return heading["number"], heading["title"], status["status"]


def test_numbers_are_consecutive() -> None:
    numbers = [int(record.name[:4]) for record in RECORDS]
    assert numbers == list(range(1, len(RECORDS) + 1))


@each_record
def test_file_name_is_kebab_case(record: Path) -> None:
    assert re.fullmatch(r"\d{4}(-[a-z0-9]+)+\.md", record.name)


@each_record
def test_heading_matches_file_number(record: Path) -> None:
    number, _, _ = summary(record)
    assert number == record.name[:4]


@each_record
def test_status_is_valid(record: Path) -> None:
    _, _, status = summary(record)
    assert VALID_STATUS.fullmatch(status)


def test_index_lists_every_record() -> None:
    index = [
        (row["file"], (row["number"], row["title"], row["status"]))
        for row in INDEX_ROW.finditer((ADR / "README.md").read_text())
    ]
    assert index == [(record.name, summary(record)) for record in RECORDS]


@each_record
def test_updates_are_dated_and_last(record: Path) -> None:
    _, found, updates = record.read_text().partition("\n## Updates\n")
    if not found:
        return
    assert "\n## " not in updates, "## Updates must be the last section"
    for line in filter(None, updates.splitlines()):
        assert re.fullmatch(r"- \d{4}-\d{2}-\d{2}: .+", line), line
