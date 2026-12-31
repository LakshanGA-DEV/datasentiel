from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest
from pydantic import ValidationError

from datasentinel_engine.contracts import Contract, evaluate_contract, suggest_contract
from datasentinel_engine.contracts.expression import parse_expression
from datasentinel_engine.errors import ExpressionError
from datasentinel_engine.profiling import profile_table

NOW = datetime(2026, 1, 2, tzinfo=UTC)
DATA = """id,age,plan,start,end,price,qty,total,note
1,34,basic,2025-12-01,2025-12-05,2.5,2,5.0,ok
2,-1,premium,2025-12-02,2025-12-01,3.0,1,3.0,
2,40,trial,2025-12-03,,1.0,4,4.5,ok
4,,basic,2026-01-01,2026-01-02,,3,9.0,late
"""


@pytest.fixture
def run(make):
    data = make(DATA)

    def evaluate(**rule):
        contract = Contract.model_validate({"rules": [{"id": "r", **rule}]})
        outcome = evaluate_contract(data.table, contract, NOW)
        return outcome.result.results[0], outcome

    return evaluate


@pytest.mark.parametrize(
    ("rule", "status", "violations"),
    [
        ({"type": "required_column", "column": "age"}, "pass", 0),
        ({"type": "required_column", "column": "gone"}, "fail", 1),
        ({"type": "column_type", "column": "price", "expected": "float"}, "pass", 0),
        ({"type": "column_type", "column": "age", "expected": "float"}, "pass", 0),
        ({"type": "column_type", "column": "price", "expected": "integer"}, "fail", 1),
        ({"type": "null_limit", "column": "age", "max_fraction": 0.25}, "pass", 1),
        ({"type": "null_limit", "column": "age", "max_fraction": 0.2}, "fail", 1),
        ({"type": "value_range", "column": "age", "min": 0, "max": 120}, "fail", 1),
        ({"type": "value_range", "column": "age", "min": 0, "tolerance": 0.4}, "pass", 1),
        ({"type": "value_range", "column": "plan", "min": 0}, "fail", 1),
        ({"type": "allowed_values", "column": "plan", "values": ["basic", "premium"]}, "fail", 1),
        ({"type": "allowed_values", "column": "id", "values": [1, 2, 4]}, "pass", 0),
        ({"type": "pattern", "column": "plan", "regex": "[a-z]+"}, "pass", 0),
        ({"type": "pattern", "column": "plan", "regex": "b.*"}, "fail", 2),
        ({"type": "unique", "column": "id"}, "fail", 1),
        ({"type": "unique", "column": "start"}, "pass", 0),
        ({"type": "primary_key", "columns": ["id", "plan"]}, "pass", 0),
        ({"type": "primary_key", "columns": ["age"]}, "fail", 1),
        ({"type": "row_count", "min": 4, "max": 4}, "pass", 0),
        ({"type": "row_count", "min": 5}, "fail", 1),
        ({"type": "freshness", "column": "start", "max_age_hours": 24}, "pass", 0),
        ({"type": "freshness", "column": "start", "max_age_hours": 23}, "fail", 1),
        ({"type": "freshness", "column": "plan", "max_age_hours": 23}, "fail", 1),
        ({"type": "no_extra_columns", "columns": list("ab")}, "fail", 9),
    ],
)
def test_rules(run, rule, status, violations):
    result, _ = run(**rule)
    assert (result.status, result.violations) == (status, violations)
    assert result.expected
    assert result.actual
    assert bool(result.recommendation) is (status == "fail")


@pytest.mark.parametrize(
    ("expression", "violations"),
    [
        ("end >= start", 1),  # Row 3 has no end date, so it is unknown and passes.
        ("end is not null and end >= start", 2),
        ("abs(total - price * qty) < 0.01", 1),
        ("if plan == 'premium' then price > 5", 1),
        ("plan in ('basic', 'premium')", 1),
        ("plan not in ('trial')", 1),
        ("not (age < 0 or age > 120)", 1),
        ("start >= '2025-12-02'", 1),
        ("length(plan) = 5 or upper(plan) == 'PREMIUM'", 0),
        ("`qty` % 2 == 0", 2),
        ("price / 0 > 1", 0),  # Undefined, hence unknown.
        ("-age <= 0", 1),
        ("note is null or trim(note) != ''", 0),
        ("2 + 3 * 2 == 8", 0),
        ("(2 + 3) * 2 == 10", 0),
    ],
)
def test_expressions(run, expression, violations):
    result, outcome = run(type="expression", expression=expression)
    assert result.violations == violations, result.actual
    assert outcome.violating_rows.sum() == violations


def test_expression_evidence_names_rows(run):
    result, _ = run(type="expression", expression="end >= start")
    assert result.evidence[0]["row"] == 2


@pytest.mark.parametrize(
    "source",
    [
        "__import__('os').system('id')", "age.__class__", "open('/etc/passwd')", "eval('1')", "lambda: 1", "age; 1",
        "[x for x in (1,2)]", "age = 1 = 2", "age", "1 + 1", "(age > 1", "age >", "", "age ** 9", "f'{age}'",
        "abs(age, 1) > 0", "'a' 'b'", "a" * 501, "(" * 60 + "1==1" + ")" * 60, "age > 0 # comment", "age @ 1",
    ],
)  # fmt: skip
def test_unsafe_or_broken_expressions_are_refused(source):
    if source == "age":
        parse_expression(source)  # A lone column is legal: it may be boolean.
        return
    with pytest.raises(ExpressionError):
        parse_expression(source)


def test_type_errors_fail_the_rule(run):
    for expression in ("plan > 3", "age", "abs(plan) > 1", "start > 'yesterday'"):
        result, _ = run(type="expression", expression=expression)
        assert result.status == "fail"
        assert "cannot be evaluated" in result.actual


def test_missing_column_never_passes(run):
    for rule in (
        {"type": "value_range", "column": "gone", "min": 0},
        {"type": "null_limit", "column": "gone", "max_fraction": 1},
        {"type": "primary_key", "columns": ["id", "gone"]},
        {"type": "expression", "expression": "gone is null"},
    ):
        result, _ = run(**rule)
        assert result.status == "fail"
        assert "gone" in result.actual


@pytest.mark.parametrize(
    "rules",
    [
        [],
        [{"id": "a", "type": "nope", "column": "x"}],
        [{"id": "a", "type": "value_range", "column": "x"}],
        [{"id": "a", "type": "value_range", "column": "x", "min": 3, "max": 1}],
        [{"id": "a", "type": "pattern", "column": "x", "regex": "("}],
        [{"id": "a", "type": "pattern", "column": "x", "regex": r"(a)\1"}],
        [{"id": "a", "type": "required_column", "column": "x", "code": "print(1)"}],
        [{"id": "a", "type": "required_column", "column": "x"}] * 2,
        [{"id": "a b", "type": "required_column", "column": "x"}],
        [{"id": "a", "type": "expression", "expression": "import os"}],
    ],
)
def test_invalid_contracts_are_refused(rules):
    with pytest.raises(ValidationError):
        Contract.model_validate({"rules": rules})


def test_hostile_pattern_finishes(make):
    # Catastrophic for backtracking engines, linear in RE2.
    d = make("s,k\n" + ("a" * 5000 + "!,1\n") * 20)
    contract = Contract.model_validate({"rules": [{"id": "r", "type": "pattern", "column": "s", "regex": "(a+)+"}]})
    assert evaluate_contract(d.table, contract, NOW).result.failed == 1


def test_suggested_contract_accepts_its_own_data(make):
    frame = pd.DataFrame(
        {"id": range(200), "v": [i % 37 - 3.5 for i in range(200)], "c": ["a", "b"] * 100, "m": [None, 1.0] * 100}
    )
    d = make(frame)
    contract = suggest_contract(profile_table(d.table))
    assert evaluate_contract(d.table, contract, NOW).result.failed == 0
    assert Contract.model_validate_json(contract.model_dump_json()) == contract


@pytest.mark.parametrize(
    ("cells", "allowed", "wrong"),
    [
        (["True", "False", "TRUE"], ["True", "False"], []),
        (["1.0", "2.0", "3.0"], ["1.0", "2.0"], [3]),
        (["1e3", "+1", "-1"], ["1e3", "+1", "-1"], []),
        (["1", "2", "2"], ["1.0"], [2, 3]),
        (["2020-01-01", "2021-01-01", "2021-01-02"], ["2020-01-01", "2021-01-01T00:00:00Z"], [3]),
        (["a", "A", "b"], ["a", "b"], [2]),
    ],
)
def test_allowed_values_may_be_written_as_in_the_file(make, cells, allowed, wrong):
    """The file says 1.0 and the stored column says 1. A contract with 1.0 used to refuse every row."""
    table = make("id,label\n" + "\n".join(f"{i},{c}" for i, c in enumerate(cells)) + "\n").table
    rule = {"id": "r", "type": "allowed_values", "column": "label", "values": allowed}
    outcome = evaluate_contract(table, Contract.model_validate({"rules": [rule]}), NOW)
    assert (outcome.violating_rows.nonzero()[0] + 1).tolist() == wrong
