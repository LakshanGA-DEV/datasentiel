"""Unusual-value detection. An anomaly is a prompt to look, never a verdict."""

from __future__ import annotations

from typing import Literal

import numpy as np
from pydantic import Field
from sklearn.ensemble import IsolationForest

from .ingestion.table import Table
from .placeholders import find_placeholders, placeholder_rows
from .profiling import excess_kurtosis, skewness
from .types import Model, Severity, finite

Method = Literal["robust_z", "iqr", "z_score", "isolation_forest", "placeholder"]
METHODS: tuple[Method, ...] = ("robust_z", "iqr", "z_score", "isolation_forest", "placeholder")


_PLACEHOLDER_RANK = 1e6


class AnomalyConfig(Model):
    methods: list[Method] = Field(default_factory=lambda: list(METHODS), min_length=1)
    robust_z_threshold: float = Field(default=5.0, gt=0, description="|0.6745 (x - median) / MAD| above this.")
    iqr_multiplier: float = Field(default=3.0, gt=0, description="Distance beyond the quartiles, in IQRs.")
    z_threshold: float = Field(default=4.0, gt=0)
    forest_trees: int = Field(default=200, ge=50, le=1000)
    forest_threshold: float = Field(
        default=0.65, gt=0.5, lt=1, description="Isolation score above this. 0.5 is ordinary, 1 is isolated."
    )
    seed: int = 7
    max_records: int = Field(default=200, ge=1, le=1000, description="Records listed. All are always counted.")


class FeatureAnomalies(Model):
    feature: str
    method: Method
    count: int
    fraction: float
    lower_bound: float | None
    upper_bound: float | None
    max_score: float | None
    #: The scale on which values were judged. Long-tailed columns are judged on a compressed one.
    scale: Literal["linear", "square root", "cube root", "logarithm"] = "linear"


class SkippedCheck(Model):
    feature: str | None
    method: Method
    reason: str


class AnomalyDetail(Model):
    feature: str
    value: float | None
    method: Method
    score: float | None
    threshold: float | None


class AnomalyRecord(Model):
    row: int
    severity: Severity
    #: Distinct methods that flagged this row.
    methods: list[Method]
    features: list[str]
    details: list[AnomalyDetail]
    isolation_score: float | None = None
    breaks_contract: bool | None = None


class MethodSummary(Model):
    method: Method
    rows: int


class ContractOverlap(Model):
    """Rows flagged as unusual versus rows that break a contract rule."""

    anomalous_only: int
    violating_only: int
    both: int


class AnomalyResult(Model):
    row_count: int
    anomalous_rows: int
    anomalous_fraction: float
    by_method: list[MethodSummary]
    by_feature: list[FeatureAnomalies]
    skipped: list[SkippedCheck]
    records: list[AnomalyRecord]
    records_shown: int
    overlap: ContractOverlap | None


_POWERS: dict[str, float] = {"linear": 1.0, "square root": 0.5, "cube root": 1 / 3, "logarithm": 0.0}


def _power(values: np.ndarray, power: float) -> np.ndarray:
    return np.log(values) if power == 0 else values**power


def _unpower(value: float, power: float) -> float:
    if power == 0:
        return float(np.exp(min(value, 700.0)))
    return float(max(value, 0.0) ** (1 / power))


def _choose_scale(values: np.ndarray) -> str:
    """The scale on which the bulk of the values is most symmetric.

    Incomes and durations have long right tails, and fences that assume
    symmetry call their ordinary large values unusual. Only quantiles are used,
    so the unusual values cannot influence the choice.
    """
    if len(values) < 100 or values.min() < 0:
        return "linear"
    levels = np.quantile(values, [0.05, 0.25, 0.5, 0.75, 0.95])
    if levels[0] == levels[2] or levels[2] == levels[4]:
        return "linear"

    def asymmetry(power: float) -> float:
        low, q1, middle, q3, high = _power(levels, power)
        outer = (high + low - 2 * middle) / (high - low)
        inner = (q3 + q1 - 2 * middle) / (q3 - q1) if q3 > q1 else outer
        return abs(float(outer)) + abs(float(inner)) / 2

    usable = {name: p for name, p in _POWERS.items() if p > 0 or values.min() > 0}
    scores = {name: asymmetry(p) for name, p in usable.items()}
    best = min(scores, key=lambda name: scores[name])
    # Leave a column alone unless another scale is clearly better.
    return best if scores["linear"] - scores[best] > 0.1 else "linear"


def _bounds(method: Method, values: np.ndarray, config: AnomalyConfig) -> tuple[float, float, float] | str:
    """(centre, scale, threshold) for scores |x - centre| / scale, or a reason to skip.

    For IQR the score is the distance beyond the nearer quartile, in IQRs.
    """
    if method == "robust_z":
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        if mad == 0:
            return "More than half of the values are identical, so the median absolute deviation is zero."
        return median, mad / 0.6745, config.robust_z_threshold
    if method == "iqr":
        q1, q3 = np.quantile(values, [0.25, 0.75])
        if q3 == q1:
            return "The interquartile range is zero."
        return float((q1 + q3) / 2), float(q3 - q1), config.iqr_multiplier
    skew, kurtosis = skewness(values), excess_kurtosis(values)
    if skew is None or kurtosis is None:
        return "The column is constant."
    if abs(skew) > 1 or kurtosis > 3:
        return (
            f"The distribution is not close to normal (skewness {skew:.2f}, excess kurtosis {kurtosis:.2f}), "
            "so a z-score would mislead."
        )
    return float(values.mean()), float(values.std(ddof=1)), config.z_threshold


def detect_anomalies(
    table: Table,
    config: AnomalyConfig | None = None,
    exclude: set[str] | None = None,
    violating_rows: np.ndarray | None = None,
) -> AnomalyResult:
    """``exclude`` lists columns that are not measurements, such as identifiers."""
    config = config or AnomalyConfig()
    rows = table.num_rows
    names = [c.name for c in table.columns if c.logical_type.is_numeric and c.name not in (exclude or set())]
    flagged: dict[Method, np.ndarray] = {method: np.zeros(rows, dtype=bool) for method in config.methods}
    # Worst score relative to its threshold, per row; ranks the record list.
    excess = np.zeros(rows)
    features: list[FeatureAnomalies] = []
    skipped: list[SkippedCheck] = []
    varying: list[str] = []
    hits: list[tuple[str, Method, np.ndarray, np.ndarray, np.ndarray | None, float | None]] = []

    for name in names:
        column = table.load(name)
        numbers = column.numeric
        usable = np.isfinite(numbers)
        values = numbers[usable]
        if "placeholder" in config.methods:
            hit = placeholder_rows(column, [p for p in find_placeholders(column) if p.certain])
            positions = np.flatnonzero(hit)
            features.append(
                FeatureAnomalies(
                    feature=name, method="placeholder", count=len(positions), fraction=len(positions) / rows,
                    lower_bound=None, upper_bound=None, max_score=None,
                )
            )  # fmt: skip
            if len(positions):
                flagged["placeholder"][positions] = True
                # Certain, whatever the distance: list these rows first.
                excess[positions] = np.maximum(excess[positions], _PLACEHOLDER_RANK)
                hits.append((name, "placeholder", positions, numbers[positions], None, None))
                # The other methods judge the real values.
                usable &= ~hit
                values = numbers[usable]
        if len(values) and values.min() < values.max():
            varying.append(name)
        scale_name = _choose_scale(values) if len(values) else "linear"
        power = _POWERS[scale_name]
        judged = values if scale_name == "linear" else _power(values, power)
        for method in config.methods:
            if method in ("isolation_forest", "placeholder"):
                continue
            if len(values) < 30:
                skipped.append(SkippedCheck(feature=name, method=method, reason="Fewer than 30 usable values."))
                continue
            limits = _bounds(method, judged, config)
            if isinstance(limits, str):
                skipped.append(SkippedCheck(feature=name, method=method, reason=limits))
                continue
            centre, scale, threshold = limits
            distance = np.abs(judged - centre) / scale
            score = distance - 0.5 if method == "iqr" else distance
            hit = score > threshold
            positions = np.flatnonzero(usable)[hit]
            reach = (threshold + 0.5 if method == "iqr" else threshold) * scale
            features.append(
                FeatureAnomalies(
                    feature=name,
                    method=method,
                    count=len(positions),
                    fraction=len(positions) / rows,
                    lower_bound=finite(centre - reach if power == 1 else _unpower(centre - reach, power)),
                    upper_bound=finite(centre + reach if power == 1 else _unpower(centre + reach, power)),
                    max_score=finite(score[hit].max()) if len(positions) else None,
                    scale=scale_name,
                )
            )
            if len(positions):
                flagged[method][positions] = True
                excess[positions] = np.maximum(excess[positions], score[hit] / threshold)
                hits.append((name, method, positions, values[hit], score[hit], threshold))

    isolation: np.ndarray | None = None
    if "isolation_forest" in config.methods:
        if len(varying) < 2 or rows < 100:
            skipped.append(
                SkippedCheck(
                    feature=None,
                    method="isolation_forest",
                    reason="Needs at least two numeric columns that vary, and 100 rows.",
                )
            )
        else:
            isolation = _isolation_scores(table, varying, config)
            hit = isolation > config.forest_threshold
            flagged["isolation_forest"] = hit
            excess[hit] = np.maximum(excess[hit], isolation[hit] / config.forest_threshold)

    any_flag = np.zeros(rows, dtype=bool)
    votes = np.zeros(rows, dtype=int)
    for method, mask in flagged.items():
        any_flag |= mask
        # A placeholder is recognised, not merely unusual, so it counts like two methods.
        votes += mask * (2 if method == "placeholder" else 1)
    positions = np.flatnonzero(any_flag)
    order = positions[np.lexsort((positions, -excess[positions], -votes[positions]))][: config.max_records]
    details: dict[int, list[AnomalyDetail]] = {int(i): [] for i in order}
    for name, method, where, values, scores, limit in hits:
        for i, value, score in zip(where, values, scores if scores is not None else [None] * len(where), strict=True):
            if int(i) in details:
                details[int(i)].append(
                    AnomalyDetail(
                        feature=name, value=finite(value), method=method, score=finite(score), threshold=limit
                    )
                )

    records = []
    for i in order.tolist():
        methods = [method for method, mask in flagged.items() if mask[i]]
        records.append(
            AnomalyRecord(
                row=i + 1,
                severity=Severity.HIGH if votes[i] >= 3 else Severity.MEDIUM if votes[i] == 2 else Severity.LOW,
                methods=methods,
                features=sorted({d.feature for d in details[i]}),
                details=details[i],
                isolation_score=finite(isolation[i]) if isolation is not None else None,
                breaks_contract=bool(violating_rows[i]) if violating_rows is not None else None,
            )
        )
    overlap = None
    if violating_rows is not None:
        overlap = ContractOverlap(
            anomalous_only=int(np.sum(any_flag & ~violating_rows)),
            violating_only=int(np.sum(~any_flag & violating_rows)),
            both=int(np.sum(any_flag & violating_rows)),
        )
    return AnomalyResult(
        row_count=rows,
        anomalous_rows=len(positions),
        anomalous_fraction=len(positions) / rows if rows else 0.0,
        by_method=[MethodSummary(method=m, rows=int(mask.sum())) for m, mask in flagged.items()],
        by_feature=sorted(features, key=lambda f: (-f.count, f.feature, f.method)),
        skipped=skipped,
        records=records,
        records_shown=len(records),
        overlap=overlap,
    )


def _isolation_scores(table: Table, names: list[str], config: AnomalyConfig) -> np.ndarray:
    """Isolation Forest scores in (0, 1). Missing values become the median.

    float32 keeps the matrix at 4 bytes per cell; trees split on order only.
    """
    matrix = np.empty((table.num_rows, len(names)), dtype=np.float32)
    for position, name in enumerate(names):
        values = table.load(name).numeric.copy()
        usable = np.isfinite(values)
        if usable.any():
            power = _POWERS[_choose_scale(values[usable])]
            values[usable] = values[usable] if power == 1 else _power(values[usable], power)
        values[~usable] = np.median(values[usable]) if usable.any() else 0.0
        limit = np.finfo(np.float32).max / 2
        matrix[:, position] = np.clip(values, -limit, limit)
    forest = IsolationForest(n_estimators=config.forest_trees, max_samples="auto", random_state=config.seed)
    # Trees cut at random between the smallest and largest value, so a long tail
    # would absorb most cuts. The compressed scale spreads them evenly.
    forest.fit(matrix)
    scores = np.empty(len(matrix))
    for start in range(0, len(matrix), 100_000):
        block = slice(start, start + 100_000)
        scores[block] = -forest.score_samples(matrix[block])
    return scores
