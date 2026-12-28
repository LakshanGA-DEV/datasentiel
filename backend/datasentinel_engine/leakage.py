"""Columns that give the label away.

A column that predicts the label almost perfectly on its own is usually a copy
of it, or something recorded after the outcome was known. A model trained on it
looks excellent and fails in production.

Each column gets a small decision tree of its own, scored on rows the tree has
not seen. A tree, unlike a correlation, also finds relations that go up and down.
"""

from __future__ import annotations

import numpy as np
from sklearn.model_selection import KFold, StratifiedKFold, cross_val_predict
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

from .ingestion.table import ColumnData, Table
from .relationships import eligible
from .types import LogicalType, Model

MAX_ROWS = 20_000
MIN_ROWS = 100
MAX_COLUMNS = 200
#: 1 is a perfect prediction, 0 no better than guessing.
THRESHOLD = 0.95


class LeakageHint(Model):
    column: str
    #: Balanced accuracy (classes) or R squared (numbers) on unseen rows, rescaled so that guessing scores 0.
    score: float
    message: str


def _codes(column: ColumnData, rows: np.ndarray) -> np.ndarray:
    """Numbers as they are; categories numbered by frequency. Missing is a value of its own."""
    if column.logical_type.is_numeric:
        values = column.numeric[rows]
        finite = np.isfinite(values)
        low = values[finite].min() if finite.any() else 0.0
        return np.where(finite, values, low - 1 - abs(low))
    order = {value: float(i) for i, value in enumerate(column.value_counts.index)}
    text = column.text.fill_null("").to_numpy()[rows]
    missing = column.missing[rows]
    return np.array([-1.0 if gone else order[v] for v, gone in zip(text, missing, strict=True)])


def _balanced_accuracy(actual: np.ndarray, predicted: np.ndarray, classes: int) -> float:
    hits = [np.mean(predicted[actual == k] == k) for k in range(classes)]
    return float((np.mean(hits) - 1 / classes) / (1 - 1 / classes))


def find_leakage(table: Table, target_column: str | None) -> list[LeakageHint]:
    if not target_column or not table.has(target_column):
        return []
    target = table.load(target_column)
    if target.logical_type in (LogicalType.DATETIME, LogicalType.UNSUPPORTED) or target.schema.all_missing:
        return []
    known = np.flatnonzero(target.usable)
    if len(known) < MIN_ROWS:
        return []
    if len(known) > MAX_ROWS:
        known = known[np.linspace(0, len(known) - 1, MAX_ROWS).astype(np.int64)]

    counts = target.value_counts
    is_class = len(counts) <= 20
    if is_class:
        # A class too rare to be in every fold cannot be scored.
        common = [v for v in counts.index if counts[v] >= 10]
        order = {value: i for i, value in enumerate(common)}
        labels = np.array([order.get(v, -1) for v in target.text.fill_null("").to_numpy()[known]])
        known, labels = known[labels >= 0], labels[labels >= 0]
        sizes = np.bincount(labels, minlength=len(common)) if len(common) else np.array([])
        if len(common) < 2 or sizes.min() < 5:
            return []
        outcome = labels.astype(float)
    elif target.logical_type.is_numeric:
        outcome = target.numeric[known]
        finite = np.isfinite(outcome)
        known, outcome = known[finite], outcome[finite]
        if len(known) < MIN_ROWS or outcome.std() == 0:
            return []
    else:
        return []

    hints = []
    for name in [c.name for c in table.columns if c.name != target_column][:MAX_COLUMNS]:
        column = table.load(name)
        if not eligible(column):
            continue
        feature = _codes(column, known).reshape(-1, 1)
        if np.ptp(feature) == 0:
            continue
        if is_class:
            tree = DecisionTreeClassifier(
                max_leaf_nodes=64, min_samples_leaf=3, class_weight="balanced", random_state=0
            )
            folds = StratifiedKFold(3, shuffle=True, random_state=0)
            predicted = cross_val_predict(tree, feature, labels, cv=folds)
            score = _balanced_accuracy(labels, predicted, len(common))
        else:
            tree = DecisionTreeRegressor(max_leaf_nodes=256, min_samples_leaf=3, random_state=0)
            predicted = cross_val_predict(tree, feature, outcome, cv=KFold(3, shuffle=True, random_state=0))
            score = 1 - float(np.sum((outcome - predicted) ** 2) / np.sum((outcome - outcome.mean()) ** 2))
        if score >= THRESHOLD:
            hints.append(
                LeakageHint(
                    column=name, score=round(score, 4),
                    message=f"'{name}' alone predicts '{target_column}' almost perfectly ({score:.0%} on unseen rows). "
                    "Check that it is known before the outcome.",
                )
            )  # fmt: skip
    return sorted(hints, key=lambda h: (-h.score, h.column))
