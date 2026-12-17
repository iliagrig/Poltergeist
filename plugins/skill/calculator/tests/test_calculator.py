import asyncio
from decimal import Decimal

import pytest
from pydantic import JsonValue

from felix_sdk import CommandError
from felix_sdk.testing import FakeContext
from felix_skill_calculator import plugin, rounded


def calculate(expression: str) -> JsonValue:
    command = plugin.commands["calculator.calculate"]
    return asyncio.run(command.run(FakeContext(), {"expression": expression}))


@pytest.mark.parametrize(
    ("expression", "result", "approximate"),
    [
        ("25 + 17", "42", False),
        ("2 + 2 * 2", "6", False),
        ("100 / 3", "33.33", True),
        ("1 / 300", "0.0033", True),
        ("0.1 + 0.2", "0.3", False),
        ("2.5 * 4", "10", False),
        ("-5 + 3", "-2", False),
        ("-2 ** 2", "-4", False),
        ("2 ** 10", "1024", False),
        ("2 ** 0.5", "1.41", True),
        ("sqrt(144)", "12", False),
        ("percent_of(15, 200)", "30", False),
        ("999999999999999", "999999999999999", False),
    ],
)
def test_calculates_and_says_whether_it_rounded(
    expression: str, result: str, approximate: bool
) -> None:
    assert calculate(expression) == {
        "kind": "calculated",
        "expression": expression,
        "result": result,
        "approximate": approximate,
    }


@pytest.mark.parametrize(
    ("expression", "reason"),
    [
        ("5 / 0", "division_by_zero"),
        ("0 / 0", "division_by_zero"),
        ("0 ** -1", "division_by_zero"),
        ("sqrt(-4)", "not_real"),
        ("(-8) ** 0.5", "not_real"),
        ("10 ** 15", "too_big"),
        ("2 ** 100", "too_big"),
        ("10 ** 10 ** 10", "too_big"),
    ],
)
def test_says_why_there_is_no_answer(expression: str, reason: str) -> None:
    assert calculate(expression) == {"kind": "cannot_calculate", "reason": reason}


@pytest.mark.parametrize(
    ("exact", "said"),
    [
        (Decimal("33.335"), Decimal("33.34")),
        (Decimal("99.999"), Decimal(100)),
        (Decimal("0.000123"), Decimal("0.00012")),
        (Decimal("-0.001"), Decimal("-0.001")),
        (Decimal("-0"), Decimal(0)),
    ],
)
def test_rounds_as_said(exact: Decimal, said: Decimal) -> None:
    assert str(rounded(exact)) == str(said)


def test_only_arithmetic_reaches_it() -> None:
    with pytest.raises(CommandError, match="isn't arithmetic"):
        calculate("__import__('os').system('ls')")
