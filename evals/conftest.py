import pytest

# Evals report what they measured, not only whether they passed.
_REPORT: list[str] = []


@pytest.fixture
def eval_report() -> list[str]:
    return _REPORT


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if _REPORT:
        terminalreporter.section("evals")
        for line in _REPORT:
            terminalreporter.write_line(line)
