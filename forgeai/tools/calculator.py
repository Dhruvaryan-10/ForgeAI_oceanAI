"""Safe arithmetic: the expression is parsed with `ast` and walked node by node.

Nothing is ever passed to eval/exec. Only numbers, arithmetic operators, brackets, lists
(for min/max/sum) and five whitelisted functions are accepted; anything else is rejected
before evaluation.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any, Callable

from .base import Tool, ToolError, require

MAX_EXPRESSION_CHARS = 200
MAX_EXPONENT = 100          # 2**99999 would happily eat memory and CPU
MAX_MAGNITUDE = 1e18        # results beyond this are almost certainly a mistake

_BINARY: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY: dict[type, Callable[[Any], Any]] = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCTIONS: dict[str, Callable[..., Any]] = {
    "round": round, "min": min, "max": max, "sum": sum, "abs": abs,
}


def _check_power(base: Any, exponent: Any) -> None:
    """Refuse powers that would be huge *before* computing them."""
    if not isinstance(base, (int, float)) or not isinstance(exponent, (int, float)):
        return  # operator.pow will raise TypeError, reported as "could not compute"
    if abs(exponent) > MAX_EXPONENT:
        raise ToolError(f"exponent too large (limit {MAX_EXPONENT}).")
    if abs(base) > 1 and exponent > 0 and math.log10(abs(base)) * exponent > math.log10(MAX_MAGNITUDE):
        raise ToolError("the result is too large.")


def _evaluate(node: ast.AST) -> Any:
    """Evaluate one whitelisted node; raise ToolError for anything else."""
    if isinstance(node, ast.Expression):
        return _evaluate(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ToolError("only numbers are allowed.")
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow):
            _check_power(left, right)
        result = _BINARY[type(node.op)](left, right)
        # Checked at every step so chains like ((10**100)**100)**100 stop early.
        if isinstance(result, (int, float)) and abs(result) > MAX_MAGNITUDE:
            raise ToolError("the result is too large.")
        return result
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_evaluate(node.operand))
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_evaluate(element) for element in node.elts]
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _FUNCTIONS:
            raise ToolError(f"only these functions are allowed: {', '.join(_FUNCTIONS)}.")
        if node.keywords:
            raise ToolError("keyword arguments are not supported.")
        return _FUNCTIONS[node.func.id](*[_evaluate(a) for a in node.args])
    raise ToolError(f"'{type(node).__name__}' is not allowed in an arithmetic expression.")


def _format(value: Any) -> str:
    if isinstance(value, list) or not isinstance(value, (int, float)):
        raise ToolError("the expression must produce a single number.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ToolError("the result is not a finite number.")
    if abs(value) > MAX_MAGNITUDE:
        raise ToolError("the result is too large.")
    if isinstance(value, float):
        return f"{value:.10g}"
    return str(value)


class Calculator(Tool):
    name = "calculator"
    description = ("Exact arithmetic on numbers (totals, unit price x quantity, percentages, "
                   "differences). Use it instead of doing maths in your head.")
    when_needed = ["arithmetic", "total", "cost", "price", "pricing", "sum", "quantity",
                   "convert", "conversion", "percentage", "percent"]
    args_schema = {
        "type": "object",
        "properties": {"expression": {"type": "string",
                                      "description": "e.g. 3 * 412.50 or round(1200 * 0.15, 2)"}},
        "required": ["expression"],
    }

    def _run(self, args: dict[str, Any]) -> str:
        expression = require(args, "expression", str).strip()
        if not expression:
            raise ToolError("the expression is empty.")
        if len(expression) > MAX_EXPRESSION_CHARS:
            raise ToolError(f"expression too long (limit {MAX_EXPRESSION_CHARS} characters).")
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError:
            raise ToolError("could not parse the expression; use numbers, + - * / ** % // and brackets.")
        try:
            value = _evaluate(tree)
        except ZeroDivisionError:
            raise ToolError("division by zero.")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ToolError(f"could not compute: {exc}.")
        return f"{expression} = {_format(value)}"
