"""Compare two versions of a dataset row by row.

Drift asks whether a column as a whole looks different. This asks whether the
values of one row are still the ones that were trusted, so a single swapped
label is found, however plausible the new one looks.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..ingestion.table import ColumnData, Table
from ..types import LogicalType


@dataclass
class RowComparison:
    """``changed`` and ``added`` have one entry per row of the current version."""

    changed: np.ndarray
    added: np.ndarray
    #: Rows of the reference that the current version no longer has.
    missing: int
    #: column -> (trusted value, value now, differs), one entry per current row.
    cells: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray]]


def _text(column: ColumnData) -> pd.Series:
    return pd.Series(column.text.to_pandas(), dtype=object).where(~column.missing, None)


def _dates(column: ColumnData) -> pd.Series | None:
    """Timestamps, or None when a value is not a date. 2026/01/02 can only mean one day; 01/02/2026 cannot be told."""
    if column.logical_type is LogicalType.DATETIME:
        return None if column.invalid.any() else column.datetimes.reset_index(drop=True)
    if column.logical_type is not LogicalType.STRING:
        return None
    parsed = pd.to_datetime(_text(column), format="%Y/%m/%d", errors="coerce", utc=True)
    return parsed if bool((parsed.notna() == ~column.missing).all()) else None


def _pair(a: ColumnData, b: ColumnData) -> tuple[pd.Series, pd.Series]:
    """Both columns in a form in which equal values are equal: 2 and 2.0, or 2026/01/02 and 2026-01-02."""
    kinds = {a.logical_type, b.logical_type}
    if all(k.is_numeric for k in kinds) and not (a.invalid.any() or b.invalid.any()):
        return pd.Series(a.numeric), pd.Series(b.numeric)
    if LogicalType.DATETIME in kinds:
        first, second = _dates(a), _dates(b)
        if first is not None and second is not None:
            return first, second
    left, right = _text(a), _text(b)
    if any(k.is_numeric for k in kinds):
        # One version holds a few words among its numbers. Numbers still compare as numbers.
        left, right = (
            pd.to_numeric(s, errors="coerce").astype(object).where(lambda n: n.notna(), s) for s in (left, right)
        )
    return left, right


def compare_rows(current: Table, reference: Table, key: list[str], columns: list[str]) -> RowComparison:
    left, right = pd.DataFrame(index=range(current.num_rows)), pd.DataFrame(index=range(reference.num_rows))
    for position, name in enumerate(key):
        left[position], right[position] = _pair(current.load(name), reference.load(name))
    names = list(left.columns)
    complete = ~left.isna().any(axis=1)
    # A repeated key in the reference is compared with its first row.
    known = right.dropna().drop_duplicates(names)
    known = known.assign(where=known.index)
    where = left.merge(known, how="left", on=names)["where"].where(complete)
    found = where.notna().to_numpy()
    place = where.fillna(0).astype(np.int64).to_numpy()
    changed = np.zeros(current.num_rows, dtype=bool)
    cells = {}
    for name in columns:
        now, before = _pair(current.load(name), reference.load(name))
        if reference.num_rows:
            then = before.iloc[place].reset_index(drop=True)
        else:
            then = pd.Series([None] * current.num_rows, dtype=object)
        gone_now, gone_then = now.isna().to_numpy(), then.isna().to_numpy()
        same = (now == then).fillna(False).to_numpy(dtype=bool) | (gone_now & gone_then)
        differs = found & ~same
        changed |= differs
        cells[name] = (then.to_numpy(dtype=object), now.to_numpy(dtype=object), differs)
    return RowComparison(
        changed=changed, added=~found, missing=len(known) - len(set(place[found].tolist())), cells=cells
    )
