"""Values that stand for "missing" but look like data.

Exports write -1, -999 or 99999 where nothing was known. Such a value passes a
type check and often lies close to real values, so outlier methods overlook it.
What gives it away is the combination of a habit (runs of nines, a lone
negative) and its position: at the very edge of the column, away from the rest.

``certain`` marks patterns that are hardly ever real data. The others are
worth a question and never affect a decision.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

from .ingestion.table import ColumnData
from .types import LogicalType, Model, clip_text

#: Text that means "no value" in every context, compared after trimming and folding case.
_NEVER_DATA = {
    "?", "??", "???", "-", "--", "---", ".", "..", "...", "#ref!", "#value!", "#div/0!", "#name?", "#num!",
    "undefined", "[object object]", "(null)", "<na>", "\\n",
}  # fmt: skip
#: Text that usually means "no value" but can be a legitimate category.
_MAYBE = {
    "unknown", "unk", "missing", "not available", "not applicable", "n.a.", "n.a", "none given", "not provided",
    "not specified", "tbd", "todo", "test", "xxx", "blank", "empty", "no data", "-1", "-999", "9999",
}  # fmt: skip
_FAKE_DATES = {"1900-01-01", "1899-12-30", "1970-01-01", "0001-01-01", "9999-12-31", "2099-12-31"}

#: A placeholder is a minority. A value held by most rows is the normal case.
_MAX_SHARE = 0.5


class Placeholder(Model):
    value: str
    count: int
    fraction: float
    certain: bool
    reason: str


def _is_filler(value: float) -> bool:
    """-1, -9 and runs of nines or eights such as 99, 999, -8888."""
    if value in (-1, -9):
        return True
    if value != round(value) or abs(value) >= 1e15:
        return False
    digits = str(abs(int(value)))
    return len(digits) >= 2 and set(digits) in ({"9"}, {"8"})


def _numeric(values: np.ndarray) -> list[tuple[float, int, bool, str]]:
    found: list[tuple[float, int, bool, str]] = []
    total = len(values)
    if total < 20:
        return found
    sample = np.unique(values[:: max(1, total // 20_000)])
    step = float(np.median(np.diff(sample))) if len(sample) > 2 else 0.0
    for lowest in (True, False):
        for _ in range(4):
            edge = float(values.min() if lowest else values.max())
            at_edge = values == edge
            count = int(at_edge.sum())
            rest = values[~at_edge]
            if len(rest) < 20 or count > _MAX_SHARE * total:
                break
            nearest = float(rest.min() if lowest else rest.max())
            if abs(edge - nearest) <= 5 * step and not (lowest and edge < 0 <= nearest):
                break  # Not apart from its neighbours: nothing below can apply. This is the usual case.
            low, high = np.quantile(rest, [0.05, 0.95])
            spread = float(high - low)
            gap = abs(edge - nearest)
            isolated = gap >= 0.25 * spread and gap > 5 * step and spread > 0
            # A natural tail thins out step by step. A lone negative beyond a hole,
            # or more common than its neighbour, was written on purpose.
            beyond_hole = gap >= 3 * step or count >= 2 * int((rest == nearest).sum())
            impossible = (count >= 3 and beyond_hole) or (isolated and _is_filler(edge))
            if lowest and edge < 0 <= nearest and impossible:
                why = "It is the only negative value in the column."
                found.append((edge, count, True, why))
            elif isolated and _is_filler(edge) and (count >= 2 or gap >= 2 * spread):
                found.append((edge, count, True, "It is a typical filler and lies far from all other values."))
            elif isolated and count >= max(3, 0.002 * total):
                found.append((edge, count, False, "It is repeated and lies apart from all other values."))
            else:
                break
            values = rest
    return found


def _label(value: float) -> str:
    return str(int(value)) if value == round(value) and abs(value) < 1e15 else f"{value:g}"


def find_placeholders(column: ColumnData) -> list[Placeholder]:
    total = int((~column.missing).sum())
    if not total:
        return []
    kind = column.logical_type
    result: list[Placeholder] = []
    if kind.is_numeric:
        numbers = column.numeric[column.usable]
        for value, count, certain, reason in _numeric(numbers[np.isfinite(numbers)]):
            result.append(
                Placeholder(value=_label(value), count=count, fraction=count / total, certain=certain, reason=reason)
            )
    elif kind is LogicalType.STRING:
        for text, count in column.value_counts.items():
            folded = str(text).strip().casefold()
            if folded in _NEVER_DATA or folded in _MAYBE:
                certain = folded in _NEVER_DATA
                result.append(
                    Placeholder(
                        value=str(clip_text(text, 40)), count=int(count), fraction=int(count) / total, certain=certain,
                        reason="This text means that no value was given." if certain
                        else "This text usually means that no value was given.",
                    )
                )  # fmt: skip
    elif kind is LogicalType.DATETIME:
        times = column.datetimes.dropna()
        if len(times) >= 20:
            first, last = times.min(), times.max()
            for moment in {first.normalize(), last.normalize()}:
                edge = moment.isoformat()[:10]
                if edge not in _FAKE_DATES:
                    continue
                at_edge = times.dt.normalize() == moment
                count = int(at_edge.sum())
                rest = times[~at_edge]
                if count > _MAX_SHARE * total or not len(rest):
                    continue
                here = times[at_edge].iloc[0]
                away = min(abs((here - rest.min()).days), abs((here - rest.max()).days))
                if away >= 365:
                    result.append(
                        Placeholder(value=str(edge), count=count, fraction=count / total, certain=True,
                                    reason="It is a common default date, far from all other dates.")
                    )  # fmt: skip
    return sorted(result, key=lambda p: (not p.certain, -p.count, p.value))


def placeholder_rows(column: ColumnData, placeholders: list[Placeholder]) -> np.ndarray:
    """Rows of a numeric column that hold one of ``placeholders``."""
    values = column.numeric
    rows = np.zeros(len(values), dtype=bool)
    for item in placeholders:
        rows |= np.isclose(values, float(item.value), rtol=1e-5, atol=0)
    return rows


def certain_placeholders(column: ColumnData) -> list[Placeholder]:
    """Those that a comparison leaves out. Dates are not compared by value."""
    if column.logical_type is LogicalType.DATETIME:
        return []
    return [p for p in find_placeholders(column) if p.certain]


def as_missing(column: ColumnData, certain: list[Placeholder]) -> tuple[ColumnData, int]:
    """The column with ``certain`` placeholders read as what they are, and their number.

    A comparison would otherwise report that a mean moved by 150 standard
    deviations when all that happened is that 3% of the values are 99999.
    """
    if not certain:
        return column, 0
    if column.logical_type.is_numeric:
        rows = placeholder_rows(column, certain)
    elif column.logical_type is LogicalType.STRING:
        names = pa.array([v for v in column.value_counts.index if str(clip_text(v, 40)) in {p.value for p in certain}])
        rows = pc.is_in(column.text, value_set=names.cast(column.text.type)).to_numpy()
    else:
        return column, 0
    arrow = pc.if_else(pa.array(rows), pa.scalar(None, column.arrow.type), column.arrow)
    return replace(column, arrow=arrow, missing=column.missing | rows, invalid=column.invalid & ~rows), int(rows.sum())
