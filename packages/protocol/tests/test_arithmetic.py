import pytest
from pydantic import BaseModel, ValidationError

from felix_protocol import Arithmetic
from felix_protocol.arithmetic import LONGEST, parse


class Sum(BaseModel):
    expression: Arithmetic


@pytest.mark.parametrize(
    ("said", "canonical"),
    [
        ("25+17", "25 + 17"),
        ("2**10", "2 ** 10"),
        ("-5 + 3", "-5 + 3"),
        ("3.5*2", "3.5 * 2"),
        ("sqrt(144)", "sqrt(144)"),
        ("percent_of(15,200)", "percent_of(15, 200)"),
        ("(2 + 2) * 2", "(2 + 2) * 2"),
    ],
)
def test_an_expression_is_kept_as_python_prints_it(said: str, canonical: str) -> None:
    assert Sum(expression=said).expression == canonical


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('ls')",
        "x + 1",
        "sqrt + 1",
        "sqrt(1, 2)",
        "sqrt(x=4)",
        "print(1)",
        "7 % 2",
        "7 // 2",
        "True + 1",
        "'a' * 3",
        "1j * 2",
        "1e999",
        "+5",
        "[1, 2]",
        "1 < 2",
        "",
        "1 +",
        "1" + "+1" * LONGEST,
    ],
)
def test_anything_but_arithmetic_is_refused(expression: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - the message names the part refused
        parse(expression)
    with pytest.raises(ValidationError):
        Sum(expression=expression)


def test_the_schema_names_its_format_and_syntax() -> None:
    schema = Sum.model_json_schema()["properties"]["expression"]
    assert schema["format"] == "arithmetic"
    assert "sqrt(x)" in schema["description"]
    assert "percent_of(p, x)" in schema["description"]
