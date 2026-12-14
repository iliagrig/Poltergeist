import logging

import pytest

from poltergeist_runtime.logs import to_stderr

ours = logging.getLogger("poltergeist_hub.adapters.node_server")
theirs = logging.getLogger("httpx")


def log_one_of_each() -> None:
    for logger in (ours, theirs):
        logger.debug("debug")
        logger.info("info")
        logger.warning("warning")


def test_our_info_shows_and_others_warnings_say_whose(capsys: pytest.CaptureFixture[str]) -> None:
    with to_stderr():
        log_one_of_each()
    assert capsys.readouterr().err == "info\nwarning\nhttpx: warning\n"


def test_verbose_shows_our_debug_and_others_info(capsys: pytest.CaptureFixture[str]) -> None:
    with to_stderr(verbose=True):
        log_one_of_each()
    assert capsys.readouterr().err == "debug\ninfo\nwarning\nhttpx: info\nhttpx: warning\n"


def test_logging_is_as_it_was_afterwards(capsys: pytest.CaptureFixture[str]) -> None:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    with to_stderr(verbose=True):
        pass
    assert (root.handlers, root.level) == (handlers, level)
    ours.info("info")
    assert capsys.readouterr().err == ""
