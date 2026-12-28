"""A small, safe expression language for row-level rules.

Expressions are tokenised, parsed into a tree and evaluated with numpy.
Python's ``eval`` is never involved and there is no way to name anything but
a column or one of the functions below.

    end_date >= start_date
    if status == 'shipped' then tracking_id is not null
    abs(total - (price * quantity)) < 0.01 and price > 0

Nulls follow SQL ``CHECK`` semantics: a row breaks the rule only when the
expression is *false*. When it is unknown because a value is missing, the row
passes. Use ``is not null`` to demand a value.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ..errors import ExpressionError
from ..ingestion.table import ColumnData
from ..types import LogicalType

MAX_LENGTH = 500
MAX_NODES = 200
MAX_DEPTH = 40

_TOKEN = re.compile(
    r"""\s*(?:
      (?P<number>\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)
    | (?P<string>'(?:[^']|'')*'|"(?:[^"]|"")*")
    | (?P<quoted>`[^`]+`)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op><=|>=|==|!=|<>|[-+*/%()<>=,])
    )""",
    re.VERBOSE,
)
_KEYWORDS = {"and", "or", "not", "in", "is", "null", "true", "false", "if", "then"}


@dataclass(frozen=True)
class Node:
    kind: str
    value: Any = None
    children: tuple[Node, ...] = ()


@dataclass
class Vector:
    """A typed column of values and the mask of rows where it is unknown."""

    kind: str  # number | text | time | bool
    values: Any
    null: np.ndarray


def _tokenise(source: str) -> list[tuple[str, str]]:
    if len(source) > MAX_LENGTH:
        raise ExpressionError(f"The expression is longer than {MAX_LENGTH} characters.")
    tokens: list[tuple[str, str]] = []
    position = 0
    stripped = source.rstrip()
    while position < len(stripped):
        match = _TOKEN.match(stripped, position)
        if match is None or match.end() == position:
            raise ExpressionError(f"Unexpected character '{stripped[position:].lstrip()[:1]}' in the expression.")
        kind = match.lastgroup or ""
        text = match.group(kind)
        if kind == "name" and text.lower() in _KEYWORDS:
            kind, text = "keyword", text.lower()
        tokens.append((kind, text))
        position = match.end()
    if len(tokens) > MAX_NODES:
        raise ExpressionError("The expression is too complex.")
    return tokens


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]) -> None:
        self.tokens = tokens
        self.position = 0
        self.depth = 0

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.position] if self.position < len(self.tokens) else ("end", "end of expression")

    def accept(self, *texts: str) -> str | None:
        kind, text = self.peek()
        if kind in ("op", "keyword") and text in texts:
            self.position += 1
            return text
        return None

    def expect(self, text: str) -> None:
        if self.accept(text) is None:
            raise ExpressionError(f"Expected '{text}' but found '{self.peek()[1]}'.")

    def parse(self) -> Node:
        node = self.statement()
        if self.peek()[0] != "end":
            raise ExpressionError(f"Unexpected '{self.peek()[1]}'.")
        return node

    def statement(self) -> Node:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise ExpressionError("The expression is nested too deeply.")
        try:
            if self.accept("if"):
                condition = self.disjunction()
                self.expect("then")
                # "if A then B" is the same as "not A or B".
                return Node("or", children=(Node("not", children=(condition,)), self.disjunction()))
            return self.disjunction()
        finally:
            self.depth -= 1

    def disjunction(self) -> Node:
        node = self.conjunction()
        while self.accept("or"):
            node = Node("or", children=(node, self.conjunction()))
        return node

    def conjunction(self) -> Node:
        node = self.negation()
        while self.accept("and"):
            node = Node("and", children=(node, self.negation()))
        return node

    def negation(self) -> Node:
        count = 0
        while self.accept("not"):
            count += 1
        node = self.comparison()
        return Node("not", children=(node,)) if count % 2 else node

    def comparison(self) -> Node:
        left = self.sum()
        if operator := self.accept("<", "<=", ">", ">=", "=", "==", "!=", "<>"):
            operator = {"=": "==", "<>": "!="}.get(operator, operator)
            return Node("compare", operator, (left, self.sum()))
        if self.accept("is"):
            negated = self.accept("not") is not None
            self.expect("null")
            node = Node("is_null", children=(left,))
            return Node("not", children=(node,)) if negated else node
        negated = self.accept("not") is not None
        if self.accept("in"):
            self.expect("(")
            options = [self.sum()]
            while self.accept(","):
                options.append(self.sum())
            self.expect(")")
            node = Node("compare", "==", (left, options[0]))
            for option in options[1:]:
                node = Node("or", children=(node, Node("compare", "==", (left, option))))
            return Node("not", children=(node,)) if negated else node
        if negated:
            raise ExpressionError("Expected 'in' after 'not'.")
        return left

    def sum(self) -> Node:
        node = self.product()
        while operator := self.accept("+", "-"):
            node = Node("arithmetic", operator, (node, self.product()))
        return node

    def product(self) -> Node:
        node = self.unary()
        while operator := self.accept("*", "/", "%"):
            node = Node("arithmetic", operator, (node, self.unary()))
        return node

    def unary(self) -> Node:
        sign = 1
        while operator := self.accept("-", "+"):
            sign = -sign if operator == "-" else sign
        node = self.primary()
        return Node("negate", children=(node,)) if sign < 0 else node

    def primary(self) -> Node:
        kind, text = self.peek()
        self.position += 1
        if kind == "number":
            return Node("number", float(text))
        if kind == "string":
            return Node("text", text[1:-1].replace(text[0] * 2, text[0]))
        if kind == "quoted":
            return Node("column", text[1:-1])
        if kind == "keyword" and text in ("true", "false"):
            return Node("bool", text == "true")
        if kind == "name":
            if self.accept("("):
                if text.lower() not in _FUNCTIONS:
                    raise ExpressionError(f"Unknown function '{text}'. Available: {', '.join(sorted(_FUNCTIONS))}.")
                argument = self.sum()
                self.expect(")")
                return Node("call", text.lower(), (argument,))
            return Node("column", text)
        if kind == "op" and text == "(":
            node = self.statement()
            self.expect(")")
            return node
        raise ExpressionError(f"Unexpected '{text}'.")


def parse_expression(source: str) -> Node:
    node = _Parser(_tokenise(source)).parse()
    if node.kind not in ("compare", "and", "or", "not", "is_null", "column", "bool"):
        raise ExpressionError("The expression must be true or false for each row, for example 'age >= 18'.")
    return node


def columns_in(node: Node) -> set[str]:
    names = {node.value} if node.kind == "column" else set()
    for child in node.children:
        names |= columns_in(child)
    return names


# -------------------------------------------------------------- evaluation


def _column(data: ColumnData) -> Vector:
    null = ~data.usable
    if data.logical_type.is_numeric:
        return Vector("number", data.numeric, null)
    if data.logical_type is LogicalType.DATETIME:
        return Vector("time", data.datetimes.to_numpy(dtype="datetime64[us]"), null)
    if data.logical_type is LogicalType.BOOLEAN:
        return Vector("bool", data.arrow.fill_null(False).to_numpy().astype(bool), null)
    return Vector("text", data.text.fill_null("").to_numpy().astype(object), null)


def _need(vector: Vector, kind: str, what: str) -> Vector:
    if vector.kind != kind:
        raise ExpressionError(f"{what} needs a {kind} value but got a {vector.kind} value.")
    return vector


def _text_function(function: Callable[[str], Any], kind: str) -> Callable[[Vector], Vector]:
    def apply(argument: Vector) -> Vector:
        _need(argument, "text", "This function")
        values = np.array([function(v) for v in argument.values], dtype=float if kind == "number" else object)
        return Vector(kind, values, argument.null)

    return apply


def _abs(argument: Vector) -> Vector:
    return Vector("number", np.abs(_need(argument, "number", "abs()").values), argument.null)


_FUNCTIONS: dict[str, Callable[[Vector], Vector]] = {
    "abs": _abs,
    "length": _text_function(len, "number"),
    "lower": _text_function(str.lower, "text"),
    "upper": _text_function(str.upper, "text"),
    "trim": _text_function(str.strip, "text"),
}


def _as_time(text: Vector) -> Vector:
    """Read text as dates, row by row. Text that is not a date is an error, not a pass."""
    known = pd.Series(text.values[~text.null], dtype="object")
    # A literal repeats one value for every row, so parse each distinct text once.
    codes, distinct = pd.factorize(known)
    parsed = pd.to_datetime(pd.Series(distinct, dtype="object"), format="ISO8601", errors="coerce", utc=True)
    if parsed.isna().any():
        raise ExpressionError("A date must be written like '2024-01-31' or '2024-01-31T08:00:00Z'.")
    values = np.full(len(text.values), np.datetime64("NaT", "us"))
    values[~text.null] = parsed.dt.tz_localize(None).to_numpy(dtype="datetime64[us]")[codes]
    return Vector("time", values, text.null)


def _compare(operator: str, left: Vector, right: Vector) -> Vector:
    if {left.kind, right.kind} == {"time", "text"}:
        # Let people write order_date >= '2024-01-01'.
        text, time = (left, right) if left.kind == "text" else (right, left)
        converted = _as_time(text)
        left, right = (converted, time) if left.kind == "text" else (time, converted)
    if left.kind != right.kind:
        raise ExpressionError(f"A {left.kind} value cannot be compared with a {right.kind} value.")
    a, b = left.values, right.values
    table: dict[str, Callable[[], Any]] = {
        "==": lambda: a == b,
        "!=": lambda: a != b,
        "<": lambda: a < b,
        "<=": lambda: a <= b,
        ">": lambda: a > b,
        ">=": lambda: a >= b,
    }
    return Vector("bool", np.asarray(table[operator](), dtype=bool), left.null | right.null)


def _evaluate(node: Node, columns: dict[str, ColumnData], rows: int) -> Vector:
    nothing = np.zeros(rows, dtype=bool)
    if node.kind == "number":
        return Vector("number", np.full(rows, node.value), nothing)
    if node.kind == "text":
        return Vector("text", np.full(rows, node.value, dtype=object), nothing)
    if node.kind == "bool":
        return Vector("bool", np.full(rows, node.value), nothing)
    if node.kind == "column":
        return _column(columns[node.value])

    parts = [_evaluate(child, columns, rows) for child in node.children]
    if node.kind == "call":
        return _FUNCTIONS[node.value](parts[0])
    if node.kind == "is_null":
        return Vector("bool", parts[0].null.copy(), nothing)
    if node.kind == "negate":
        return Vector("number", -_need(parts[0], "number", "'-'").values, parts[0].null)
    if node.kind == "compare":
        return _compare(node.value, parts[0], parts[1])
    if node.kind == "arithmetic":
        a, b = (_need(part, "number", f"'{node.value}'") for part in parts)
        with np.errstate(all="ignore"):
            operation = {"+": np.add, "-": np.subtract, "*": np.multiply, "/": np.divide, "%": np.mod}[node.value]
            values = operation(a.values, b.values)
        # x / 0 is unknown, as in SQL.
        undefined = (b.values == 0) if node.value in "/%" else nothing
        # So is infinity minus infinity.
        return Vector("number", values, a.null | b.null | undefined | np.isnan(values))
    if node.kind == "not":
        inner = _need(parts[0], "bool", "'not'")
        return Vector("bool", ~inner.values, inner.null)

    a, b = (_need(part, "bool", f"'{node.kind}'") for part in parts)
    a_true, a_false = a.values & ~a.null, ~a.values & ~a.null
    b_true, b_false = b.values & ~b.null, ~b.values & ~b.null
    if node.kind == "and":
        true, false = a_true & b_true, a_false | b_false
    else:
        true, false = a_true | b_true, a_false & b_false
    return Vector("bool", true, ~(true | false))


def find_violations(node: Node, columns: dict[str, ColumnData], rows: int) -> np.ndarray:
    """Rows where the expression is false. Unknown rows are not violations."""
    result = _need(_evaluate(node, columns, rows), "bool", "The expression")
    return ~result.values & ~result.null
