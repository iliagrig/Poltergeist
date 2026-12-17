from importlib.resources import files
from pathlib import Path

import pytest

from felix_hub.adapters.expressions import Expressions

EXPRESSIONS = Expressions(files("felix_hub") / "language")


@pytest.mark.parametrize(
    ("text", "expression"),
    [
        ("сколько будет двадцать пять плюс семнадцать", "25 + 17"),
        ("сколько будет пятнадцать процентов от двухсот", "percent_of(15, 200)"),
        ("сто сорок четыре разделить на двенадцать", "144 / 12"),
        ("семь умножить на восемь", "7 * 8"),
        ("два в степени десять", "2 ** 10"),
        ("корень из ста сорока четырёх", "sqrt(144)"),
        ("корень из минус четырёх", "sqrt(-4)"),
        ("сколько будет минус пять плюс три", "-5 + 3"),
        ("три целых пять десятых умножить на два", "3.5 * 2"),
        ("две целых двадцать пять сотых плюс один", "2.25 + 1"),
        ("сколько будет 2 плюс 2 умножить на 2", "2 + 2 * 2"),
        ("сколько будет семь в квадрате", "7 ** 2"),
        ("сколько будет 1 000 000 разделить на 3", "1000000 / 3"),
        ("2,5 \u00d7 4", "2.5 * 4"),
        ("15% от 80", "percent_of(15, 80)"),
    ],
)
def test_reads_russian(text: str, expression: str) -> None:
    assert EXPRESSIONS.read(text, "ru") == expression


@pytest.mark.parametrize(
    ("text", "expression"),
    [
        ("what's twelve times seven", "12 * 7"),
        ("what is twenty percent of one hundred fifty", "percent_of(20, 150)"),
        ("two point five plus three", "2.5 + 3"),
        ("two point two five times four", "2.25 * 4"),
        ("a hundred divided by three", "100 / 3"),
        ("what's 15% of 80", "percent_of(15, 80)"),
        ("two to the power of ten", "2 ** 10"),
        ("square root of one hundred forty four", "sqrt(144)"),
        ("seven squared", "7 ** 2"),
        ("what's 1,000 times 2.5", "1000 * 2.5"),
        ("\u221a144 + 1", "sqrt(144) + 1"),
    ],
)
def test_reads_english(text: str, expression: str) -> None:
    assert EXPRESSIONS.read(text, "en") == expression


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("поставь таймер на 5 минут", "ru"),
        ("минус пять градусов", "ru"),  # a sign, not an operation
        ("сколько будет пять", "ru"),
        ("сколько будет 2 2", "ru"),
        ("сколько будет пять плюс", "ru"),
        ("сколько дней до 9 мая", "ru"),
        ("set a timer for 3 minutes", "en"),
        ("what's 7 % 2", "en"),  # no modulo
    ],
)
def test_a_phrase_without_an_operation_on_numbers_has_none(text: str, language: str) -> None:
    assert EXPRESSIONS.read(text, language) is None


def test_digits_and_symbols_need_no_word_list(tmp_path: Path) -> None:
    assert Expressions(tmp_path).read("Wie viel ist 2,5 \u00d7 4?", "de") == "2.5 * 4"


@pytest.mark.parametrize(
    ("text", "language", "numbers"),
    [
        ("сколько будет двадцать пять плюс семнадцать", "ru", ["двадцать пять", "семнадцать"]),
        ("three point five times 2", "en", ["three point five", "2"]),
        ("таймер на 5 минут", "ru", []),  # no expression, so its number stays as said
    ],
)
def test_tells_where_an_expressions_numbers_are(
    text: str, language: str, numbers: list[str]
) -> None:
    assert [text[start:end] for start, end in EXPRESSIONS.where(text, language)] == numbers


def test_a_bad_word_list_fails_at_load(tmp_path: Path) -> None:
    (tmp_path / "xx.toml").write_text('[arithmetic]\n"%" = ["mod"]\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"xx\.toml"):
        Expressions(tmp_path)
