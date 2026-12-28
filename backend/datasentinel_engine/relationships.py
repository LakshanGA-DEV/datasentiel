"""How columns go together, and whether that changed.

Two datasets can agree column by column and still describe different worlds:
shuffle one column and every distribution stays the same while each relation to
it disappears. This module measures relations between pairs of columns.

Every column becomes one or more *signals*: a number becomes its rank, a
category becomes a yes/no signal for each of its frequent values. The relation
of two signals is their correlation. For two numeric columns that is Spearman's
rho.

Whether a correlation changed is tested with its large-sample variance, taken
from the influence function ``x*y - r/2 * (x^2 + y^2)`` of standardised values,
which assumes nothing about the distributions. All pairs are computed at once
with matrix products, block by block.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
from scipy import special, stats

from .ingestion.table import ColumnData, Table
from .types import LogicalType, Model, clip_text

#: More rows add precision nobody needs here, and cost time. Above this,
#: evenly spaced rows are used and the result says how many.
MAX_ROWS = 50_000
MAX_COLUMNS = 40
MAX_LEVELS = 8
#: A category needs this many rows on each side to say something about a relation.
MIN_LEVEL_ROWS = 50
MIN_ROWS = 200
_BLOCK = 8_192


def eligible(column: ColumnData) -> bool:
    """Numbers and categories, without constants, identifiers and free text."""
    kind = column.logical_type
    if column.schema.all_missing or not (kind.is_numeric or kind.is_categorical):
        return False
    if kind is LogicalType.FLOAT:
        return True  # A constant column is dropped when its signal has no spread.
    distinct, present = column.distinct_count(), int((~column.missing).sum())
    if distinct < 2:
        return False
    if kind is LogicalType.STRING:
        return distinct <= max(50, 0.2 * present)
    if kind is LogicalType.INTEGER and distinct >= 0.9 * present:
        values = column.numeric[column.usable]
        return bool(values.max() - values.min() + 1 > 1.5 * distinct)  # Row numbers relate to nothing.
    return True


def _rows_used(total: int) -> np.ndarray | slice:
    return slice(None) if total <= MAX_ROWS else np.linspace(0, total - 1, MAX_ROWS).astype(np.int64)


@dataclass
class Signals:
    """Standardised signals of one dataset, 0 where missing."""

    owners: list[str] = field(default_factory=list)
    labels: list[str | None] = field(default_factory=list)
    values: list[np.ndarray] = field(default_factory=list)
    present: list[np.ndarray] = field(default_factory=list)

    @property
    def keys(self) -> list[tuple[str, str | None]]:
        return list(zip(self.owners, self.labels, strict=True))

    def _add(self, owner: str, label: str | None, signal: np.ndarray, known: np.ndarray) -> None:
        used = signal[known]
        if len(used) < MIN_LEVEL_ROWS or (spread := float(used.std())) == 0:
            return
        standard = np.zeros(len(signal), dtype=np.float32)
        standard[known] = (used - used.mean()) / spread
        self.owners.append(owner)
        self.labels.append(label)
        self.values.append(standard)
        self.present.append(known)

    def add_column(self, column: ColumnData, levels: list[str]) -> None:
        rows = _rows_used(len(column))
        if column.logical_type.is_numeric:
            numbers = column.numeric[rows]
            known = np.isfinite(numbers)
            ranks = np.zeros(len(numbers))
            ranks[known] = stats.rankdata(numbers[known])
            self._add(column.name, None, ranks, known)
            return
        known = ~column.missing[rows]
        text = column.text.fill_null("").to_numpy()[rows]
        # The second of two values mirrors the first, so one signal says it all.
        for level in levels[:1] if len(levels) == 2 and column.distinct_count() == 2 else levels:
            self._add(column.name, str(clip_text(level, 40)), (text == level).astype(float), known)


def _levels(columns: list[ColumnData]) -> list[str]:
    """Values frequent enough on every side, most frequent first."""
    if columns[0].logical_type.is_numeric:
        return []
    counts = [c.value_counts for c in columns]
    shared = [v for v in counts[0].index if all(v in c.index and c[v] >= MIN_LEVEL_ROWS for c in counts)]
    return [str(v) for v in shared[:MAX_LEVELS]]


def _correlate(s: Signals, order: list[int] | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Correlation, its sampling variance and the pair count for all signals."""
    order = order if order is not None else list(range(len(s.values)))
    size, rows = len(order), len(s.values[0])
    count, sx, sxx, sxy, s22, s31, s40 = (np.zeros((size, size)) for _ in range(7))
    for start in range(0, rows, _BLOCK):
        block = slice(start, start + _BLOCK)
        x = np.column_stack([s.values[i][block] for i in order]).astype(np.float64)
        m = np.column_stack([s.present[i][block] for i in order]).astype(np.float64)
        x2 = x * x
        count += m.T @ m
        sx += x.T @ m
        sxx += x2.T @ m
        sxy += x.T @ x
        s22 += x2.T @ x2
        s31 += (x2 * x).T @ x
        s40 += (x2 * x2).T @ m
    n = np.maximum(count, 1.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = sx / n  # [i, j]: mean of i over the rows where j is known, too.
        square = sxx / n - mean**2
        scale = np.sqrt(square * square.T)
        r = np.clip(np.where(scale > 0, (sxy / n - mean * mean.T) / scale, 0.0), -1.0, 1.0)
        both = s22 / n / (square * square.T)
        cubic = s31 / n / (square * scale)
        fourth = s40 / n / (square * square)
        variance = both - r * (cubic + cubic.T) + r * r / 4 * (fourth + 2 * both + fourth.T)
    variance = np.where(np.isfinite(variance), np.maximum(variance, 1e-6), np.inf)
    return r, variance / n, count


class Association(Model):
    """The strongest relation between two columns of one dataset."""

    a: str
    b: str
    #: The category it is about, when a column holds categories.
    a_level: str | None = None
    b_level: str | None = None
    #: From -1 to 1. For two numeric columns this is Spearman's rank correlation.
    strength: float


class Relationships(Model):
    columns: list[str]
    rows_used: int
    #: Strongest absolute relation of each pair, in the order of ``columns``.
    matrix: list[list[float]]
    strongest: list[Association]


def _pairs(owners: list[str]) -> list[tuple[int, int]]:
    n = len(owners)
    return [(i, j) for i in range(n) for j in range(i + 1, n) if owners[i] != owners[j]]


def measure_relationships(table: Table, minimum: float = 0.3) -> Relationships | None:
    """Relations inside one dataset, for its profile."""
    if table.num_rows < MIN_ROWS:
        return None
    signals = Signals()
    for name in table.column_names:
        if len(set(signals.owners)) == MAX_COLUMNS:
            break
        column = table.load(name)
        if eligible(column):
            signals.add_column(column, _levels([column]))
    names = list(dict.fromkeys(signals.owners))
    if len(names) < 2:
        return None
    r, _, count = _correlate(signals)
    position = {name: i for i, name in enumerate(names)}
    matrix = np.eye(len(names))
    best: dict[tuple[str, str], Association] = {}
    for i, j in _pairs(signals.owners):
        if count[i, j] < MIN_ROWS:
            continue
        a, b = signals.owners[i], signals.owners[j]
        value = float(r[i, j])
        if abs(value) > matrix[position[a], position[b]]:
            matrix[position[a], position[b]] = matrix[position[b], position[a]] = abs(value)
            best[(a, b)] = Association(
                a=a, b=b, a_level=signals.labels[i], b_level=signals.labels[j], strength=round(value, 4)
            )
    strongest = sorted((x for x in best.values() if abs(x.strength) >= minimum), key=lambda x: -abs(x.strength))
    return Relationships(
        columns=names, rows_used=len(signals.values[0]), strongest=strongest[:30],
        matrix=[[round(float(v), 3) for v in row] for row in matrix],
    )  # fmt: skip


@dataclass(frozen=True)
class PairChange:
    a: str
    b: str
    a_level: str | None
    b_level: str | None
    before: float
    after: float
    p_value: float


def compare_relationships(
    names: list[str],
    reference: Callable[[str], ColumnData],
    current: Callable[[str], ColumnData],
) -> list[PairChange]:
    """How the relation of each pair of columns changed.

    A pair of categorical columns has several signals. Its p-value is the
    smallest one times their number (Bonferroni), so many categories are no
    head start.
    """
    before, after = Signals(), Signals()
    used = 0
    for name in names:
        if used == MAX_COLUMNS:
            break
        a, b = reference(name), current(name)
        if min(len(a), len(b)) < MIN_ROWS:
            return []
        if eligible(a) and eligible(b):
            levels = _levels([a, b])
            before.add_column(a, levels)
            after.add_column(b, levels)
            used += 1
    after_index = {key: i for i, key in enumerate(after.keys)}
    shared = [(i, after_index[key]) for i, key in enumerate(before.keys) if key in after_index]
    if len({before.owners[i] for i, _ in shared}) < 2:
        return []
    r1, v1, c1 = _correlate(before, [i for i, _ in shared])
    r2, v2, c2 = _correlate(after, [j for _, j in shared])
    p = 2 * special.ndtr(-np.abs(r2 - r1) / np.sqrt(v1 + v2))
    keys = [before.keys[i] for i, _ in shared]
    options: dict[tuple[str, str], list[tuple[int, int]]] = {}
    for i, j in _pairs([owner for owner, _ in keys]):
        if min(c1[i, j], c2[i, j]) >= MIN_ROWS:
            options.setdefault((keys[i][0], keys[j][0]), []).append((i, j))
    changes = []
    for (a_name, b_name), cells in options.items():
        smallest = float(min(p[c] for c in cells)) * len(cells)
        # Show the largest of the credible changes, or the most credible one.
        credible = [c for c in cells if p[c] * len(cells) <= 0.01]
        i, j = max(credible, key=lambda c: abs(r2[c] - r1[c])) if credible else min(cells, key=lambda c: p[c])
        changes.append(
            PairChange(a_name, b_name, keys[i][1], keys[j][1], float(r1[i, j]), float(r2[i, j]), min(1.0, smallest))
        )
    return changes
