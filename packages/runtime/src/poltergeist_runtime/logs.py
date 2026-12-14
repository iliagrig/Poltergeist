"""Log records to stderr, where a terminal shows them and a service manager collects them."""

import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

OURS: Final = "poltergeist_"
"""Every Poltergeist package and plugin imports under a name that starts with it."""


@contextmanager
def to_stderr(*, verbose: bool = False) -> Iterator[None]:
    """Polter's own records from info, or debug if `verbose`; other libraries' from warning,
    or info if `verbose`: their info is chatty, such as a line per HTTP request."""
    handler = logging.StreamHandler(sys.stderr)
    ours, theirs = (logging.DEBUG, logging.INFO) if verbose else (logging.INFO, logging.WARNING)
    handler.addFilter(lambda record: record.levelno >= (ours if _ours(record) else theirs))
    handler.setFormatter(_Formatter())
    root = logging.getLogger()
    level = root.level
    root.addHandler(handler)
    root.setLevel(min(ours, theirs))
    try:
        yield
    finally:
        root.removeHandler(handler)
        root.setLevel(level)


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        # A library's record names its logger: a stray warning says whose it is.
        return text if _ours(record) else f"{record.name}: {text}"


def _ours(record: logging.LogRecord) -> bool:
    return record.name.startswith(OURS)
