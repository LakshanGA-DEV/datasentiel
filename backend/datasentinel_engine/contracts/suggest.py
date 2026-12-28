"""Draft a contract from a profile.

The draft describes what this dataset looks like, not what is correct. A
person has to review it before it guards anything.
"""

from __future__ import annotations

import math

from ..profiling import DatasetProfile
from ..types import LogicalType, Severity
from . import models as m


def _round_out(value: float, up: bool) -> float:
    if value == 0:
        return 0.0
    scale = 10 ** (math.floor(math.log10(abs(value))) - 1)
    return float(f"{(math.ceil(value / scale) if up else math.floor(value / scale)) * scale:.6g}")


def suggest_contract(profile: DatasetProfile) -> m.Contract:
    rules: list[m.Rule] = [m.RowCount(id="row_count", severity=Severity.HIGH, min=max(1, profile.row_count // 2))]
    used: set[str] = {"row_count"}

    def rule_id(prefix: str, column: str) -> str:
        base = candidate = f"{prefix}.{m.slug(column)}"
        number = 2
        while candidate in used:
            candidate = f"{base}_{number}"
            number += 1
        used.add(candidate)
        return candidate

    # A very wide table would exceed the rule limit. Keep the rules that matter most.
    budget = m.MAX_RULES // max(1, profile.column_count)
    for c in profile.columns:
        rules.append(m.RequiredColumn(id=rule_id("required", c.name), column=c.name, severity=Severity.CRITICAL))
        if c.logical_type is LogicalType.UNSUPPORTED or c.missing_count == c.count:
            continue
        rules.append(
            m.ColumnType(id=rule_id("type", c.name), column=c.name, expected=c.logical_type, severity=Severity.CRITICAL)
        )
        if budget < 4:
            continue
        limit = 0.0 if c.missing_count == 0 else min(1.0, math.ceil(c.missing_fraction * 1.5 * 100) / 100)
        rules.append(
            m.NullLimit(id=rule_id("nulls", c.name), column=c.name, max_fraction=limit, severity=Severity.HIGH)
        )
        if c.is_potential_identifier:
            repeated = c.unique_count < c.count - c.missing_count
            rules.append(
                m.Unique(
                    id=rule_id("unique", c.name),
                    column=c.name,
                    # The data already breaks this rule, so a person should decide whether it blocks.
                    severity=Severity.HIGH if repeated else Severity.CRITICAL,
                )
            )
        elif c.usual_min is not None and c.usual_max is not None:
            # New data will exceed the extremes seen so far, more so in small or
            # long-tailed samples. The draft guards against impossible values;
            # gradual change is the drift detector's task. Placeholders such as
            # -999 are not part of the range, so the draft reports them.
            margin = max(c.usual_max - c.usual_min, 0.1 * abs(c.usual_max))
            low = 0.0 if c.usual_min >= 0 else _round_out(c.usual_min - margin, up=False)
            high = _round_out(c.usual_max + margin, up=True)
            rules.append(
                m.ValueRange(
                    id=rule_id("range", c.name),
                    column=c.name,
                    severity=Severity.MEDIUM,
                    min=low,
                    max=high,
                    tolerance=0.001,
                )
            )
        elif c.categorical and 0 < c.unique_count <= 20 and c.categorical.other_count == 0:
            rules.append(
                m.AllowedValues(
                    id=rule_id("allowed", c.name),
                    column=c.name,
                    severity=Severity.MEDIUM,
                    values=sorted(
                        v.value
                        for v in c.categorical.top_values
                        if v.value not in {p.value for p in c.placeholders if p.certain}
                    )
                    or [v.value for v in c.categorical.top_values],
                )
            )
    return m.Contract(rules=rules)
