"""Run a contract against a table and collect evidence for each rule."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from ..errors import ExpressionError
from ..ingestion.inference import parse_datetimes, parse_numbers
from ..ingestion.table import ColumnData, Table
from ..types import LogicalType, Model, Severity, clip_text
from . import models as m
from .expression import columns_in, find_violations, parse_expression
from .rows import compare_rows

EVIDENCE_ROWS = 5


class RuleResult(Model):
    rule_id: str
    rule_type: str
    description: str
    column: str | None
    severity: Severity
    status: Literal["pass", "fail"]
    expected: str
    actual: str
    checked: int
    violations: int
    violation_fraction: float
    #: Row numbers (1 = first data row) and values of the first violations.
    evidence: list[dict[str, Any]]
    recommendation: str


class ContractResult(Model):
    passed: int
    failed: int
    failed_by_severity: dict[str, int]
    results: list[RuleResult]


@dataclass
class ContractOutcome:
    """The stored result plus the rows that broke a value rule."""

    result: ContractResult
    violating_rows: np.ndarray
    #: rule id -> (values checked, values violating); used for the validity score.
    value_checks: dict[str, tuple[int, int]] = field(default_factory=dict)


@dataclass
class _Check:
    passed: bool
    expected: str
    actual: str
    advice: str
    checked: int = 0
    violations: int = 0
    evidence: list[dict[str, Any]] = field(default_factory=list)
    rows: np.ndarray | None = None
    #: Rows to name for a rule whose findings are not wrong values, such as gaps.
    listed: np.ndarray | None = None


def _percent(part: int, whole: int) -> str:
    return f"{part / whole:.2%}" if whole else "0%"


def _share(value: float) -> str:
    return f"{value * 100:g}%"


def _number(value: float | None) -> str:
    if value is None:
        return "–"
    return f"{value:g}" if abs(value) < 1e15 else f"{value:.6g}"


class _Evaluator:
    def __init__(self, table: Table, as_of: datetime, reference: Table | None = None) -> None:
        self.table = table
        self.reference = reference
        self.as_of = as_of
        self._cached: ColumnData | None = None

    def load(self, name: str) -> ColumnData:
        # Contracts list several rules per column in a row; keep the last one.
        if self._cached is None or self._cached.name != name:
            self._cached = self.table.load(name)
        return self._cached

    def missing_column(self, rule: Any) -> str | None:
        names: list[str] = []
        if isinstance(rule, (m.NoExtraColumns, m.RowCount)):
            return None
        if isinstance(rule, m.PrimaryKey):
            names = rule.columns
        elif isinstance(rule, m.Expression):
            names = sorted(columns_in(parse_expression(rule.expression)))
        elif isinstance(rule, m.MatchesReference):
            names = [*rule.key, *rule.columns]
        else:
            names = [rule.column]
        return next((name for name in names if not self.table.has(name)), None)

    def run(self, rule: Any) -> _Check:
        absent = self.missing_column(rule)
        if absent is not None:
            # A rule that cannot be checked is a failure, never a pass.
            return _Check(
                passed=False,
                expected=describe(rule),
                actual=f"Column '{absent}' is not in the dataset.",
                advice=f"Restore column '{absent}' or remove the rule if the column was dropped on purpose.",
                checked=1 if isinstance(rule, m.RequiredColumn) else 0,
                violations=1 if isinstance(rule, m.RequiredColumn) else 0,
            )
        check: _Check = getattr(self, f"_{rule.type}")(rule)
        return check

    # ---- schema and table rules

    def _required_column(self, rule: m.RequiredColumn) -> _Check:
        return _Check(True, describe(rule), "Column is present.", "", checked=1)

    def _column_type(self, rule: m.ColumnType) -> _Check:
        schema = self.table.schema_of(rule.column)
        actual = schema.logical_type
        if schema.all_missing:
            return _Check(
                False,
                describe(rule),
                "Every value is missing, so the type cannot be verified.",
                f"Find out why '{rule.column}' arrives empty.",
                checked=1,
                violations=1,
            )
        # Whole numbers are valid floats.
        ok = actual is rule.expected or (rule.expected is LogicalType.FLOAT and actual is LogicalType.INTEGER)
        text = actual.value
        if ok and schema.invalid_count:
            column = self.load(rule.column)
            return self._values(
                rule, column.invalid, ~column.missing, column,
                f"Find where the {schema.invalid_count:,} unreadable values enter the pipeline.",
            )  # fmt: skip
        return _Check(
            ok, describe(rule), f"Type is {text}.",
            f"Check the export or parsing step that turned '{rule.column}' into {text}.",
            checked=1, violations=0 if ok else 1,
        )  # fmt: skip

    def _no_extra_columns(self, rule: m.NoExtraColumns) -> _Check:
        extra = [name for name in self.table.column_names if name not in set(rule.columns)]
        shown = ", ".join(extra[:10]) + (f" and {len(extra) - 10} more" if len(extra) > 10 else "")
        return _Check(
            not extra, describe(rule), f"Unexpected columns: {shown}." if extra else "No unexpected columns.",
            "Add the new columns to the contract or stop exporting them.",
            checked=len(self.table.column_names), violations=len(extra),
        )  # fmt: skip

    def _row_count(self, rule: m.RowCount) -> _Check:
        rows = self.table.num_rows
        ok = (rule.min is None or rows >= rule.min) and (rule.max is None or rows <= rule.max)
        return _Check(
            ok, describe(rule), f"{rows:,} rows.",
            "Check whether the extract is partial, duplicated or covers the wrong period.",
            checked=1, violations=0 if ok else 1,
        )  # fmt: skip

    def _freshness(self, rule: m.Freshness) -> _Check:
        column = self.load(rule.column)
        advice = "Check whether the upstream job ran and whether its schedule changed."
        if column.logical_type is not LogicalType.DATETIME:
            return _Check(
                False, describe(rule), f"Type is {column.logical_type.value}, so freshness cannot be checked.",
                "Store timestamps in ISO 8601 format.", checked=1, violations=1,
            )  # fmt: skip
        times = column.datetimes.dropna()
        if times.empty:
            return _Check(False, describe(rule), "No timestamps.", advice, checked=1, violations=1)
        newest = times.max()
        age = (self.as_of - newest.to_pydatetime()).total_seconds() / 3600
        ok = age <= rule.max_age_hours
        return _Check(
            ok, describe(rule),
            f"Newest value is {newest.isoformat()}, {age:,.1f} hours before the analysis at {self.as_of.isoformat()}.",
            advice, checked=1, violations=0 if ok else 1,
        )  # fmt: skip

    # ---- value rules

    def _null_limit(self, rule: m.NullLimit) -> _Check:
        column = self.load(rule.column)
        total, missing = len(column), int(column.missing.sum())
        fraction = missing / total if total else 0.0
        ok = fraction <= rule.max_fraction
        return _Check(
            ok, describe(rule), f"{missing:,} of {total:,} values are missing ({fraction:.2%}).",
            f"Find out when '{rule.column}' started to go missing: source outage, join miss or optional field.",
            checked=total, violations=missing, listed=column.missing,
            evidence=[] if ok else [{"row": int(i) + 1, "value": None} for i in np.flatnonzero(column.missing)[:EVIDENCE_ROWS]],
        )  # fmt: skip

    def _values(self, rule: Any, bad: np.ndarray, checked: np.ndarray, column: ColumnData, advice: str) -> _Check:
        total, count = int(checked.sum()), int(bad.sum())
        fraction = count / total if total else 0.0
        ok = fraction <= getattr(rule, "tolerance", 0.0)
        positions = np.flatnonzero(bad)[:EVIDENCE_ROWS]
        values = column.arrow.take(pa.array(positions)).to_pylist() if len(positions) else []
        return _Check(
            ok, describe(rule), f"{count:,} of {total:,} values break the rule ({_percent(count, total)}).", advice,
            checked=total, violations=count, rows=bad,
            evidence=[{"row": int(i) + 1, "value": clip_text(v)} for i, v in zip(positions, values, strict=True)],
        )  # fmt: skip

    def _value_range(self, rule: m.ValueRange) -> _Check:
        column = self.load(rule.column)
        if not column.logical_type.is_numeric:
            return _Check(
                False, describe(rule), f"Type is {column.logical_type.value}, so the range cannot be checked.",
                f"Fix the type of '{rule.column}' first.", checked=1, violations=1,
            )  # fmt: skip
        values = column.numeric
        with np.errstate(invalid="ignore"):
            bad = np.isinf(values) | column.invalid
            if rule.min is not None:
                bad = bad | (values < rule.min)
            if rule.max is not None:
                bad = bad | (values > rule.max)
        return self._values(
            rule, bad & ~column.missing, ~column.missing, column,
            f"Trace the listed rows of '{rule.column}' to their source; check units and sentinel values such as -999.",
        )  # fmt: skip

    def _allowed_values(self, rule: m.AllowedValues) -> _Check:
        column = self.load(rule.column)
        allowed = pc.is_in(column.text, value_set=pa.array(rule.values, type=column.text.type)).to_numpy() | _means(
            column, rule.values
        )
        bad = ~allowed & ~column.missing
        return self._values(
            rule, bad, ~column.missing, column,
            f"Decide whether the new values of '{rule.column}' are valid. If so, add them to the contract.",
        )  # fmt: skip

    def _pattern(self, rule: m.Pattern) -> _Check:
        column = self.load(rule.column)
        matched = pc.match_substring_regex(column.text, rf"^(?:{rule.regex})$").fill_null(True).to_numpy()
        return self._values(
            rule, ~matched, ~column.missing, column, f"Check the formatting step that produces '{rule.column}'."
        )

    def _unique(self, rule: m.Unique) -> _Check:
        return self._keys(rule, [rule.column])

    def _primary_key(self, rule: m.PrimaryKey) -> _Check:
        return self._keys(rule, rule.columns, reject_null=True)

    def _keys(self, rule: Any, names: list[str], reject_null: bool = False) -> _Check:
        hashes = self.table.row_hashes(names)
        null = np.zeros(len(hashes), dtype=bool)
        for name in names:
            null |= self.load(name).missing
        # First occurrence is fine; every later one is a violation.
        _, first = np.unique(hashes, return_index=True)
        repeated = np.ones(len(hashes), dtype=bool)
        repeated[first] = False
        repeated &= ~null
        bad = repeated | null if reject_null else repeated
        total = len(hashes) if reject_null else int((~null).sum())
        count = int(bad.sum())
        detail = f"{int(repeated.sum()):,} repeated"
        if reject_null:
            detail += f" and {int(null.sum()):,} null"
        positions = np.flatnonzero(bad)[:EVIDENCE_ROWS]
        evidence: list[dict[str, Any]] = [{"row": int(i) + 1} for i in positions]
        for name in names:
            values = self.load(name).arrow.take(pa.array(positions)).to_pylist() if len(positions) else []
            for item, value in zip(evidence, values, strict=True):
                item[name] = clip_text(value)
        return _Check(
            count == 0, describe(rule), f"{detail} keys in {total:,} rows.",
            "Look for a repeated load or a join that multiplies rows.",
            checked=total, violations=count, evidence=evidence, rows=bad,
        )  # fmt: skip

    def _expression(self, rule: m.Expression) -> _Check:
        node = parse_expression(rule.expression)
        names = sorted(columns_in(node))
        columns = {name: self.table.load(name) for name in names}
        rows = self.table.num_rows
        try:
            bad = find_violations(node, columns, rows)
        except ExpressionError as error:
            return _Check(
                False, describe(rule), f"The rule cannot be evaluated: {error.message}",
                "Correct the expression or the column types.", checked=1, violations=1,
            )  # fmt: skip
        count = int(bad.sum())
        fraction = count / rows if rows else 0.0
        positions = np.flatnonzero(bad)[:EVIDENCE_ROWS]
        evidence: list[dict[str, Any]] = [{"row": int(i) + 1} for i in positions]
        for name in names:
            values = columns[name].arrow.take(pa.array(positions)).to_pylist() if len(positions) else []
            for item, value in zip(evidence, values, strict=True):
                item[name] = clip_text(value)
        return _Check(
            fraction <= rule.tolerance, describe(rule),
            f"{count:,} of {rows:,} rows break the rule ({_percent(count, rows)}).",
            "Inspect the listed rows and the step that computes these columns.",
            checked=rows, violations=count, evidence=evidence, rows=bad,
        )  # fmt: skip

    def _matches_reference(self, rule: m.MatchesReference) -> _Check:
        if self.reference is None:
            return _Check(
                False, describe(rule), "No reference version was compared, so the rows cannot be checked.",
                "Set a baseline for the dataset or name a reference version, and run a full analysis.",
            )  # fmt: skip
        reference = self.reference
        gone = next((n for n in [*rule.key, *rule.columns] if not reference.has(n)), None)
        if gone is not None:
            return _Check(
                False, describe(rule), f"The reference version has no column '{gone}'.",
                "Choose a reference version with the same columns.",
            )  # fmt: skip
        found = compare_rows(self.table, reference, rule.key, rule.columns)
        changed, added, rows = int(found.changed.sum()), int(found.added.sum()), self.table.num_rows
        bad = found.changed if rule.allow_new_rows else found.changed | found.added
        count, compared = int(bad.sum()), rows - added if rule.allow_new_rows else rows
        parts = [f"{changed:,} of {rows - added:,} rows found again have other values"]
        parts += [f"{added:,} rows are new"] if added else []
        parts += [f"{found.missing:,} trusted rows are missing"] if found.missing else []
        # Finding none of the trusted rows again is not agreement.
        ok = rows > added and (count / compared if compared else 0.0) <= rule.tolerance
        ok = ok and (rule.allow_missing_rows or found.missing == 0)
        evidence: list[dict[str, Any]] = []
        for i in np.flatnonzero(bad)[:EVIDENCE_ROWS]:
            item: dict[str, Any] = {"row": int(i) + 1}
            for name, (then, now, differs) in found.cells.items():
                if differs[i]:
                    item |= {"column": name, "trusted": _plain(then[i]), "now": _plain(now[i])}
                    break
            evidence.append(item)
        return _Check(
            ok, describe(rule), "; ".join(parts) + ".",
            "Compare the listed rows with the trusted version. If the new values are right, make this version the "
            "baseline.",
            checked=compared, violations=count, evidence=evidence, rows=bad,
        )  # fmt: skip


def _means(column: ColumnData, values: list[str]) -> np.ndarray:
    """Which values are one of ``values`` when both are read as the type of the column. A file that says True, 1.0 or
    +1 is stored as true, 1 and 1, and a contract may say either."""
    listed = pa.chunked_array([pa.array(values, type=pa.string())])
    kind = column.logical_type
    if kind.is_numeric:
        numbers = parse_numbers(listed)
        return np.isin(column.numeric, numbers[~np.isnan(numbers)])
    if kind is LogicalType.DATETIME:
        return column.datetimes.isin(parse_datetimes(listed).dropna()).to_numpy()
    if kind is LogicalType.BOOLEAN:
        found: np.ndarray = pc.is_in(
            column.text, value_set=pa.array([v.strip().lower() for v in values], type=column.text.type)
        ).to_numpy()
        return found
    return np.zeros(len(column), dtype=bool)


def _plain(value: Any) -> Any:
    """A missing value is None, whatever the type of the column."""
    return None if value is None or value != value else clip_text(value)


def describe(rule: Any) -> str:
    """A plain sentence for what the rule expects."""
    tolerance = getattr(rule, "tolerance", 0.0)
    suffix = f", with up to {_share(tolerance)} exceptions" if tolerance else ""
    match rule:
        case m.RequiredColumn():
            return f"Column '{rule.column}' exists"
        case m.ColumnType():
            return f"'{rule.column}' has type {rule.expected.value}"
        case m.NullLimit():
            return f"At most {_share(rule.max_fraction)} of '{rule.column}' is missing"
        case m.ValueRange():
            if rule.min is None:
                return f"'{rule.column}' ≤ {_number(rule.max)}{suffix}"
            if rule.max is None:
                return f"'{rule.column}' ≥ {_number(rule.min)}{suffix}"
            return f"'{rule.column}' is between {_number(rule.min)} and {_number(rule.max)}{suffix}"
        case m.AllowedValues():
            shown = ", ".join(rule.values[:6]) + (f" and {len(rule.values) - 6} more" if len(rule.values) > 6 else "")
            return f"'{rule.column}' is one of: {shown}{suffix}"
        case m.Pattern():
            return f"'{rule.column}' matches {rule.regex}{suffix}"
        case m.Unique():
            return f"'{rule.column}' has no repeated values"
        case m.PrimaryKey():
            return f"({', '.join(rule.columns)}) identifies each row"
        case m.RowCount():
            if rule.min is None:
                return f"At most {rule.max:,} rows"
            if rule.max is None:
                return f"At least {rule.min:,} rows"
            return f"Between {rule.min:,} and {rule.max:,} rows"
        case m.Freshness():
            return f"The newest '{rule.column}' is at most {_number(rule.max_age_hours)} hours old"
        case m.NoExtraColumns():
            return f"Only the {len(rule.columns)} listed columns exist"
        case m.Expression():
            return f"{rule.expression}{suffix}"
        case m.MatchesReference():
            shown = ", ".join(rule.columns[:6]) + (
                f" and {len(rule.columns) - 6} more" if len(rule.columns) > 6 else ""
            )
            return f"Each ({', '.join(rule.key)}) keeps its trusted {shown}{suffix}"
    raise TypeError(f"Unknown rule {rule!r}")


_VALUE_RULES = {"value_range", "allowed_values", "pattern", "expression", "column_type", "matches_reference"}


def rows_breaking(table: Table, rule: m.Rule, as_of: datetime, reference: Table | None = None) -> np.ndarray:
    """Every row number (1 = first data row) that breaks a rule. A report keeps only the first few."""
    check = _Evaluator(table, as_of, reference).run(rule)
    bad = check.rows if check.rows is not None else check.listed
    return np.flatnonzero(bad) + 1 if bad is not None else np.array([], dtype=np.int64)


def evaluate_contract(
    table: Table, contract: m.Contract, as_of: datetime, reference: Table | None = None
) -> ContractOutcome:
    """Evaluate every rule. ``as_of`` is the clock of freshness rules, ``reference`` the version to match."""
    evaluator = _Evaluator(table, as_of, reference)
    results: list[RuleResult] = []
    rows = np.zeros(table.num_rows, dtype=bool)
    value_checks: dict[str, tuple[int, int]] = {}
    for rule in contract.rules:
        check = evaluator.run(rule)
        if check.rows is not None:
            rows |= check.rows
            if rule.type in _VALUE_RULES:
                value_checks[rule.id] = (check.checked, check.violations)
        results.append(
            RuleResult(
                rule_id=rule.id,
                rule_type=rule.type,
                description=rule.description or describe(rule),
                column=getattr(rule, "column", None),
                severity=rule.severity,
                status="pass" if check.passed else "fail",
                expected=check.expected,
                actual=check.actual,
                checked=check.checked,
                violations=check.violations,
                violation_fraction=check.violations / check.checked if check.checked else 0.0,
                evidence=check.evidence,
                recommendation="" if check.passed else rule.recommendation or check.advice,
            )
        )
    failed = [r for r in results if r.status == "fail"]
    by_severity = {s.value: sum(r.severity is s for r in failed) for s in Severity}
    return ContractOutcome(
        result=ContractResult(
            passed=len(results) - len(failed),
            failed=len(failed),
            failed_by_severity=by_severity,
            results=results,
        ),
        violating_rows=rows,
        value_checks=value_checks,
    )
