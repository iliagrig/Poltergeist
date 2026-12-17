"""Arithmetic in a phrase: «пятнадцать процентов от двухсот» → `percent_of(15, 200)`. See
docs/architecture/intents.md#arguments.

Operations and decimals in words come from each language's word list beside its pack; numbers in
words, from number-parser; digits and symbols work in any language.
"""

import ast
import re
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from importlib.resources.abc import Traversable
from typing import Final, Literal, cast

from babel import UnknownLocaleError
from babel.numbers import get_group_symbol
from number_parser import parse_number
from pydantic import BaseModel, Field

from felix_hub.adapters.durations import NUMBER_WORDS
from felix_protocol.arithmetic import parse

LONGEST_NUMBER: Final = 8
"""Words in a number: «один миллион двести тридцать четыре тысячи пятьсот шестьдесят семь»."""
SYMBOLS: Final = {
    "+": "+",
    "-": "-",
    "\u2212": "-",  # minus sign
    "\u2013": "-",  # en dash
    "*": "*",
    "\u00d7": "*",  # multiplication sign
    "\u00b7": "*",  # middle dot
    "/": "/",
    "\u00f7": "/",  # division sign
    "^": "**",
    "**": "**",
    "\u221a": "sqrt",
}
"""What digits come with in any language: «2,5 \u00d7 4», "\u221a144"."""

_TOKENS: Final = re.compile(r"\d+(?:[.,]\d+)*|\*\*|[^\W\d_]+|[^\w\s]")
_THOUSANDS: Final = re.compile(r"\d{3}")
_GROUP: Final = re.compile(r"\d{1,3}")

type _Kind = Literal["number", "operator", "sqrt", "power", "point", "denominator", "word"]


class _Decimals(BaseModel, extra="forbid", frozen=True):
    point: tuple[str, ...] = ()
    tenths: tuple[str, ...] = Field((), alias="10")
    hundredths: tuple[str, ...] = Field((), alias="100")
    thousandths: tuple[str, ...] = Field((), alias="1000")


class _ArithmeticWords(BaseModel, extra="forbid", frozen=True):
    plus: tuple[str, ...] = Field((), alias="+")
    minus: tuple[str, ...] = Field((), alias="-")
    times: tuple[str, ...] = Field((), alias="*")
    divided_by: tuple[str, ...] = Field((), alias="/")
    power: tuple[str, ...] = Field((), alias="**")
    percent_of: tuple[str, ...] = ()
    sqrt: tuple[str, ...] = ()
    squared: tuple[str, ...] = ()
    cubed: tuple[str, ...] = ()
    decimals: _Decimals = Field(default_factory=lambda: _Decimals.model_validate({}))


class _WordList(BaseModel, frozen=True):
    arithmetic: _ArithmeticWords = Field(
        default_factory=lambda: _ArithmeticWords.model_validate({})
    )


@dataclass(frozen=True)
class _Token:
    kind: _Kind
    value: str
    """A number's digits, an operator in Python, a power's exponent or a denominator."""
    start: int
    end: int
    raw: str = ""


type _Phrases = list[tuple[tuple[str, ...], _Kind, str]]


class Expressions:
    """Reads arithmetic in the languages with a word list, `<language>.toml` in `directory`, and
    in digits and symbols in any."""

    def __init__(self, directory: Traversable) -> None:
        self._phrases: dict[str, _Phrases] = {}
        for file in directory.iterdir():
            if file.name.endswith(".toml"):
                try:
                    words = _WordList.model_validate(tomllib.loads(file.read_text("utf-8")))
                except ValueError as error:
                    raise ValueError(f"{file.name}: {error}") from error
                self._phrases[file.name.removesuffix(".toml")] = _phrases(words.arithmetic)

    def read(self, text: str, language: str) -> str | None:
        """As `Arithmetic` has it; None if the phrase holds no operation on numbers."""
        found = self._found(text, language)
        return found[0] if found else None

    def where(self, text: str, language: str) -> list[tuple[int, int]]:
        """Where the expression's numbers are said, for the matcher to hear them as X."""
        found = self._found(text, language)
        return found[1] if found else []

    def _found(self, text: str, language: str) -> tuple[str, list[tuple[int, int]]] | None:
        tokens = _decimals(list(self._tokens(text, language)))
        python = _python(tokens)
        if python is None:
            return None
        try:
            tree = _percent_of(ast.parse(python, mode="eval").body)
            expression = ast.unparse(parse(ast.unparse(tree)))
        except SyntaxError, ValueError:
            return None
        return expression, [(t.start, t.end) for t in tokens if t.kind == "number"]

    def _tokens(self, text: str, language: str) -> Iterator[_Token]:
        """Phrases from the word list, the longest first; digits and symbols; numbers in words."""
        words: list[_Token] = []
        for token in self._marked(text, language):
            if token.kind == "word":
                words.append(token)
                continue
            yield from self._numbers(words, language)
            words = []
            yield token
        yield from self._numbers(words, language)

    def _marked(self, text: str, language: str) -> Iterator[_Token]:
        said = [
            _Token("word", _normal(m.group()), m.start(), m.end(), m.group())
            for m in _TOKENS.finditer(text)
        ]
        phrases = self._phrases.get(language, [])
        at = 0
        while at < len(said):
            if phrase := next((p for p in phrases if _starts(said, at, p[0])), None):
                words, kind, value = phrase
                yield _Token(kind, value, said[at].start, said[at + len(words) - 1].end)
                at += len(words)
            else:
                yield _digits_or_symbol(said[at], language)
                at += 1

    def _numbers(self, words: list[_Token], language: str) -> Iterator[_Token]:
        """Numbers in words, each the longest run number-parser reads: «сто сорок четыре»."""
        at = 0
        while at < len(words):
            size, number = _number_at(words, at, language)
            if number is None:
                yield words[at]
                at += 1
            else:
                yield _Token("number", str(number), words[at].start, words[at + size - 1].end)
                at += size


def _number_at(words: list[_Token], at: int, language: str) -> tuple[int, int | None]:
    """Words a number starting at `at` takes: number words, maybe a word between them, as in
    "one hundred and fifty"; it ends on a number word."""
    if language not in NUMBER_WORDS or _number(words[at].value, language) is None:
        return 0, None
    ends = [at + 1]
    while ends[-1] < len(words) and ends[-1] - at < LONGEST_NUMBER:
        next_ = ends[-1] + (_number(words[ends[-1]].value, language) is None)
        if next_ >= len(words) or _number(words[next_].value, language) is None:
            break
        ends.append(next_ + 1)
    for end in reversed(ends):
        said = " ".join(word.value for word in words[at:end])
        if (number := _number(said, language)) is not None:
            return end - at, number
    return 0, None


@lru_cache(maxsize=4096)
def _number(said: str, language: str) -> int | None:
    """number-parser's reading, kept: it takes 0.1 ms a word, and a phrase's words recur."""
    number: int | None = parse_number(said, language=language)
    return number


def _phrases(words: _ArithmeticWords) -> _Phrases:
    kinds: list[tuple[tuple[str, ...], _Kind, str]] = [
        (words.plus, "operator", "+"),
        (words.minus, "operator", "-"),
        (words.times, "operator", "*"),
        (words.divided_by, "operator", "/"),
        (words.power, "operator", "**"),
        (words.percent_of, "operator", "%"),
        (words.sqrt, "sqrt", "sqrt"),
        (words.squared, "power", "2"),
        (words.cubed, "power", "3"),
        (words.decimals.point, "point", ""),
        (words.decimals.tenths, "denominator", "10"),
        (words.decimals.hundredths, "denominator", "100"),
        (words.decimals.thousandths, "denominator", "1000"),
    ]
    phrases = [
        (tuple(_normal(t.group()) for t in _TOKENS.finditer(said)), kind, value)
        for spelled, kind, value in kinds
        for said in spelled
    ]
    return sorted(phrases, key=lambda phrase: -len(phrase[0]))


def _normal(word: str) -> str:
    return word.casefold().replace("ё", "\u0435")


def _starts(said: list[_Token], at: int, phrase: tuple[str, ...]) -> bool:
    return tuple(token.value for token in said[at : at + len(phrase)]) == phrase


def _digits_or_symbol(token: _Token, language: str) -> _Token:
    if token.raw[0].isdigit() and (number := _digits(token.raw, language)) is not None:
        return _Token("number", number, token.start, token.end, token.raw)
    if symbol := SYMBOLS.get(token.raw):
        return _Token("sqrt" if symbol == "sqrt" else "operator", symbol, token.start, token.end)
    return token


def _digits(raw: str, language: str) -> str | None:
    """«2,5» in Russian, "1,000" in English: the language's group symbol before three digits."""
    try:
        group = get_group_symbol(language)
    except UnknownLocaleError, ValueError:
        group = ""
    if group in {",", "."}:
        raw = re.sub(rf"\{group}(?=\d{{3}}(?!\d))", "", raw)
    try:
        return str(Decimal(raw.replace(",", ".")))
    except InvalidOperation:
        return None


def _decimals(tokens: list[_Token]) -> list[_Token]:
    """«3 целых 5 десятых» → 3.5, "2 point 2 5" → 2.25, «1 000 000» → 1000000: one number each."""
    joined: list[_Token] = []
    at = 0
    while at < len(tokens):
        token = tokens[at]
        whole = joined[-1] if joined and joined[-1].kind == "number" else None
        if whole and _GROUP.fullmatch(whole.raw) and _THOUSANDS.fullmatch(token.raw):
            # «1 000 000», as Russian STT writes it
            grouped = whole.value + token.raw
            joined[-1] = _Token("number", grouped, whole.start, token.end, token.raw)
            at += 1
            continue
        if token.kind == "point":
            digits, end, at = "", token.end, at + 1
            while at < len(tokens) and tokens[at].kind == "number" and "." not in tokens[at].value:
                digits, end, at = digits + tokens[at].value, tokens[at].end, at + 1
            if not digits:
                return []  # a point with no digits after it
            fraction = Decimal(digits).scaleb(-len(digits))
            if at < len(tokens) and tokens[at].kind == "denominator":
                fraction, end, at = (
                    Decimal(digits) / Decimal(tokens[at].value),
                    tokens[at].end,
                    at + 1,
                )
            start = whole.start if whole else token.start
            value = (Decimal(whole.value) if whole else Decimal(0)) + fraction
            if whole:
                joined.pop()
            joined.append(_Token("number", str(value), start, end))
            continue
        joined.append(token)
        at += 1
    return joined


def _python(tokens: list[_Token]) -> str | None:
    """In Python's syntax, `%` for percent of; None unless numbers and operations alternate."""
    parts: list[str] = []
    operand_next, closes, operations = True, 0, 0
    for token in tokens:
        match token.kind, operand_next:
            case "number", True:
                parts += [token.value, ")" * closes]
                operand_next, closes = False, 0
            case "operator", True if token.value == "-":
                parts.append("-")
            case "sqrt", True:
                parts.append("sqrt(")
                closes, operations = closes + 1, operations + 1
            case "operator", False:
                parts.append(f" {token.value} ")
                operand_next, operations = True, operations + 1
            case "power", False:
                parts.append(f" ** {token.value}")
                operations += 1
            case "word", _:
                continue
            case _:
                return None
    return "".join(parts) if parts and not operand_next and operations else None


def _percent_of(node: ast.expr) -> ast.expr:
    """`15 % 200` → `percent_of(15, 200)`: `%` parses as tight as `*`, as "percent of" binds."""

    class PercentOf(ast.NodeTransformer):
        def visit_BinOp(self, node: ast.BinOp) -> ast.expr:
            self.generic_visit(node)
            if isinstance(node.op, ast.Mod):
                return ast.Call(ast.Name("percent_of"), [node.left, node.right], [])
            return node

    return cast("ast.expr", PercentOf().visit(node))
