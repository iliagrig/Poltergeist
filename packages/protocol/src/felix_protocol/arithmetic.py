"""Arithmetic expressions: Python's syntax, cut down. See docs/architecture/intents.md#arguments.

`25 + 17`, `2 ** 10`, `sqrt(144)`, `percent_of(15, 200)`: numbers, `+ - * / **`, unary minus,
parentheses and these functions. Read with `parse`, never `eval`: an expression may come from a
phrase or an LLM.
"""

import ast
import math
from typing import Annotated, Final

from pydantic import AfterValidator, Field

FUNCTIONS: Final = {"sqrt": 1, "percent_of": 2}
"""Each function and how many arguments it takes: `percent_of(p, x)` is p percent of x."""
LONGEST: Final = 200
"""Characters; nested deeper, Python's parser runs out of stack."""

_OPERATORS: Final = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.USub)


def parse(expression: str) -> ast.expr:
    """The expression's tree; ValueError if it's longer than `LONGEST` or anything else."""
    if len(expression) > LONGEST:
        raise ValueError(f"an expression is at most {LONGEST} characters")
    try:
        tree = ast.parse(expression, mode="eval").body
    except SyntaxError as error:
        raise ValueError(f"not an expression: {expression!r}") from error
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if not _allowed(node, called=id(node) in called):
            raise ValueError(f"{ast.unparse(node)!r} isn't arithmetic")
    return tree


def _allowed(node: ast.AST, *, called: bool) -> bool:
    """`called`: the node is a call's function."""
    match node:
        case ast.Constant(value=value):  # not True, which is an int too
            return type(value) is int or (type(value) is float and math.isfinite(value))
        case ast.BinOp() | ast.UnaryOp() | ast.Load():
            return True
        case ast.Call(func=ast.Name(id=name), args=args, keywords=[]):
            return FUNCTIONS.get(name) == len(args)
        case ast.Name(id=name):
            return called and name in FUNCTIONS
        case _:
            return isinstance(node, _OPERATORS)


def _canonical(expression: str) -> str:
    return ast.unparse(parse(expression))


Arithmetic = Annotated[
    str,
    AfterValidator(_canonical),
    Field(
        # For an LLM, which writes it from its JSON Schema: docs/architecture/agent.md#prompt
        description=(
            "Python syntax: numbers, + - * / **, parentheses, sqrt(x), "
            "and percent_of(p, x) for p percent of x"
        ),
        json_schema_extra={"format": "arithmetic"},
    ),
]
"""An arithmetic expression, as `parse` reads it, spaced as Python prints it: `25 + 17`."""
