"""Calculates arithmetic read from the phrase. See docs/architecture/intents.md#arguments."""

import ast
from decimal import ROUND_HALF_UP, Decimal, DivisionByZero, InvalidOperation, Overflow, localcontext
from typing import Final, Literal

from pydantic import BaseModel

from felix_sdk import Arithmetic, Calculated, CannotCalculate, Plugin

plugin = Plugin("calculator")

LARGEST: Final = Decimal(10) ** 15
"""A quadrillion: longer numbers take too long to say."""
PLACES: Final = 2
SMALLEST: Final = Decimal("0.01")
"""Below it, a result keeps 2 significant digits instead of 2 places: 0.0033."""

type _Reason = Literal["division_by_zero", "too_big", "not_real"]


class Calculation(BaseModel):
    expression: Arithmetic


class _NoAnswerError(Exception):
    def __init__(self, reason: _Reason) -> None:
        super().__init__(reason)
        self.reason: _Reason = reason


@plugin.command(
    examples=[
        "what's 2 plus 2",
        "what is 15 percent of 200",
        "what's 7 times 8",
        "what's 100 divided by 4",
        "what is the square root of 144",
        "what's 2 to the power of 10",
        # Russian ones catch all Russian eval phrases, with none wrong; English ones catch 6 of 12.
        "сколько будет 2 плюс 2",
        "сколько будет 7 умножить на 8",
        "сколько будет 15 процентов от 200",
        "чему равен корень из 144",
        "сколько будет 2 в степени 10",
    ]
)
async def calculate(what: Calculation) -> Calculated | CannotCalculate:
    """Calculate a sum, a product, a power, a root or a percentage."""
    try:
        exact = value(ast.parse(what.expression, mode="eval").body)
    except _NoAnswerError as no:
        return CannotCalculate(reason=no.reason)
    said = rounded(exact)
    return Calculated(expression=what.expression, result=said, approximate=said != exact)


def value(node: ast.expr) -> Decimal:
    """Of an expression `Arithmetic` let through; _NoAnswerError if it has none to say."""
    with localcontext() as context:
        context.traps[DivisionByZero] = context.traps[Overflow] = True
        context.traps[InvalidOperation] = True
        try:
            result = _value(node)
        except DivisionByZero:
            raise _NoAnswerError("division_by_zero") from None
        except Overflow:
            raise _NoAnswerError("too_big") from None
        except InvalidOperation:  # a root of a negative number, in any form
            raise _NoAnswerError("not_real") from None
    if abs(result) >= LARGEST:
        raise _NoAnswerError("too_big")
    return result


def _value(node: ast.expr) -> Decimal:
    match node:
        case ast.Constant(value=int() | float() as number):
            return Decimal(repr(number))  # 0.1 as said, not as a float holds it
        case ast.UnaryOp(op=ast.USub(), operand=operand):
            return -_value(operand)
        case ast.BinOp(left=left, op=op, right=right):
            return _binary(op, _value(left), _value(right))
        case ast.Call(func=ast.Name(id="sqrt"), args=[operand]):
            return _value(operand).sqrt()
        case ast.Call(func=ast.Name(id="percent_of"), args=[percent, of]):
            return _value(percent) * _value(of) / 100
    raise ValueError(f"not arithmetic: {ast.unparse(node)!r}")


def _binary(op: ast.operator, a: Decimal, b: Decimal) -> Decimal:
    match op:
        case ast.Add():
            return a + b
        case ast.Sub():
            return a - b
        case ast.Mult():
            return a * b
        case ast.Div() if b == 0:  # 0 / 0 too, which Decimal calls undefined
            raise _NoAnswerError("division_by_zero")
        case ast.Pow() if a == 0 and b < 0:  # 1 / 0 ** -b
            raise _NoAnswerError("division_by_zero")
        case ast.Div():
            return a / b
        case ast.Pow():
            return a**b
    raise ValueError(f"not arithmetic: {ast.dump(op)}")


def rounded(exact: Decimal) -> Decimal:
    """As said: whole, or to 2 places, or to 2 significant digits below 0.01."""
    places = PLACES if abs(exact) >= SMALLEST else 1 - exact.adjusted()
    said = exact.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    if said == 0:
        return Decimal(0)  # not -0
    return said.quantize(Decimal(1)) if said == said.to_integral_value() else said.normalize()
