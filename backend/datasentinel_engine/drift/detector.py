"""Feature-by-feature comparison of two datasets and its classification.

How a feature is classified (see docs/DRIFT_DETECTION.md):

1. Fewer than ``min_samples`` usable values on either side: insufficient evidence.
2. Is the change *detectable*? The primary test (KS for numbers, chi-square
   for categories) must reject after Benjamini-Hochberg correction.
3. Is the change *large enough to matter*? PSI, the normalised Wasserstein
   distance (numbers) or the share of rows that moved (categories) must pass a
   configured threshold, and PSI must also exceed what sampling noise alone
   would produce.

Both are needed. A detectable but tiny change and a large one that chance
explains are both reported as "no significant drift", with a note.

Pairs of columns are compared as well, because a relation can break while
every single column looks the same (see ``relationships``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

import numpy as np
import pandas as pd

from ..ingestion.table import ColumnData, Table
from ..placeholders import Placeholder, as_missing, certain_placeholders
from ..relationships import compare_relationships
from ..schema import SchemaChange, compare_schemas
from ..types import LogicalType, Model, Severity, clip_text, finite
from . import metrics
from .config import DriftConfig

OTHER = "(other)"


class DriftClass(StrEnum):
    NONE = "no_significant_drift"
    POTENTIAL = "potential_drift"
    SIGNIFICANT = "significant_drift"
    INSUFFICIENT = "insufficient_evidence"


_SEVERITY = {
    DriftClass.NONE: Severity.INFORMATIONAL,
    DriftClass.POTENTIAL: Severity.MEDIUM,
    DriftClass.SIGNIFICANT: Severity.HIGH,
    DriftClass.INSUFFICIENT: Severity.LOW,
}


class StatTest(Model):
    name: str
    statistic: float | None
    p_value: float | None
    #: P-value of the feature after Benjamini-Hochberg correction over all compared features.
    q_value: float | None = None
    method: str
    degrees_of_freedom: int | None = None
    applicable: bool = True
    limitation: str


class Missingness(Model):
    reference_fraction: float
    current_fraction: float
    difference: float
    difference_low: float
    difference_high: float
    p_value: float
    q_value: float | None = None
    classification: DriftClass
    #: Certain placeholders such as -999. They are counted as missing above.
    reference_placeholders: int = 0
    current_placeholders: int = 0

    @property
    def note(self) -> str:
        return " (placeholders included)" if self.reference_placeholders + self.current_placeholders else ""


class Distribution(Model):
    """Both samples on the same bins, for plotting. Shares sum to 1 per side."""

    kind: Literal["histogram", "categories"]
    edges: list[float] | None = None
    labels: list[str] | None = None
    reference: list[float]
    current: list[float]
    #: Extreme values were counted in the outermost bins to keep the rest readable.
    clipped: bool = False


class FeatureDrift(Model):
    feature: str
    role: Literal["feature", "label"]
    kind: Literal["numeric", "categorical"]
    treated_as_discrete: bool = False
    classification: DriftClass
    severity: Severity
    reference_size: int
    current_size: int
    psi: float | None = None
    psi_noise_floor: float | None = None
    js_divergence: float | None = None
    wasserstein: float | None = None
    wasserstein_normalized: float | None = None
    #: Categories: smallest share of rows that must change category to turn one mix into the other.
    share_moved: float | None = None
    #: Label only: largest factor by which the share of one class grew or shrank.
    class_ratio: float | None = None
    #: Infinite values are left out of the comparison and counted here.
    infinite_values: int = 0
    tests: list[StatTest] = []
    summary: dict[str, float | None] = {}
    unseen_categories: list[str] = []
    unseen_fraction: float = 0.0
    vanished_categories: list[str] = []
    missingness: Missingness
    distribution: Distribution | None = None
    reasons: list[str] = []

    @property
    def effect(self) -> str:
        """The effect sizes in one phrase, for gate messages."""
        parts = [f"PSI {self.psi:.3f}"] if self.psi is not None else []
        if self.wasserstein_normalized is not None:
            parts.append(f"moved {self.wasserstein_normalized:.2f} σ")
        if self.share_moved is not None:
            parts.append(f"{self.share_moved:.1%} of rows moved")
        return ", ".join(parts)


class NotCompared(Model):
    """A column whose values are not comparable. Its missing share still is."""

    column: str
    reason: str
    missingness: Missingness


class RelationshipChange(Model):
    """The relation of two columns before and after, as a correlation."""

    a: str
    b: str
    a_level: str | None = None
    b_level: str | None = None
    reference: float
    current: float
    difference: float
    p_value: float
    q_value: float
    classification: DriftClass
    severity: Severity

    @property
    def pair(self) -> str:
        def side(name: str, level: str | None) -> str:
            return f"'{name}'" + (f" (= {level})" if level else "")

        return f"{side(self.a, self.a_level)} and {side(self.b, self.b_level)}"


class DriftResult(Model):
    classification: DriftClass
    compared_features: int
    significant_features: list[str]
    potential_features: list[str]
    insufficient_features: list[str]
    drifted_share: float
    label_shift: DriftClass | None
    schema_changes: list[SchemaChange]
    missingness_drift: list[str]
    features: list[FeatureDrift]
    not_compared: list[NotCompared]
    reference_rows: int
    current_rows: int
    #: Pairs of columns whose relation changed. Pairs that did not change are only counted.
    relationships: list[RelationshipChange] = []
    compared_relationships: int = 0

    def missingness_by_column(self) -> list[tuple[str, Missingness]]:
        """Every shared column, including those whose values are not comparable."""
        return [(f.feature, f.missingness) for f in self.features] + [
            (n.column, n.missingness) for n in self.not_compared
        ]


@dataclass
class _Work:
    """A feature between measuring (per column) and classifying (all columns)."""

    result: FeatureDrift
    p_value: float | None = None
    primary: StatTest | None = None
    effect_notes: list[str] = field(default_factory=list)


_KS_NOTE = (
    "Assumes independent rows. Tied values make the p-value conservative. "
    "Less sensitive to changes in the tails than in the centre."
)
_NEW_NOTE = "Assumes independent rows. Counts the most frequent category that the reference never had."
_CHI_NOTE = "Assumes independent rows and expected counts of at least 5 in most cells."


def _percent(value: float) -> str:
    return f"{value:.1%}"


def _missingness(reference: ColumnData, current: ColumnData, placeholders: tuple[int, int]) -> Missingness:
    n, m = len(reference), len(current)
    a, b = int(reference.missing.sum()), int(current.missing.sum())
    _, p_value = metrics.two_proportion_z(a, n, b, m)
    low, high = metrics.newcombe_interval(a, n, b, m)
    return Missingness(
        reference_fraction=a / n, current_fraction=b / m, difference=b / m - a / n,
        difference_low=low, difference_high=high, p_value=p_value, classification=DriftClass.NONE,
        reference_placeholders=placeholders[0], current_placeholders=placeholders[1],
    )  # fmt: skip


def _plot_histogram(reference: np.ndarray, current: np.ndarray) -> Distribution:
    pooled_low = min(np.quantile(reference, 0.005), np.quantile(current, 0.005))
    pooled_high = max(np.quantile(reference, 0.995), np.quantile(current, 0.995))
    if pooled_low == pooled_high:
        pooled_low, pooled_high = min(reference.min(), current.min()), max(reference.max(), current.max())
    if pooled_low == pooled_high:
        pooled_low, pooled_high = pooled_low - 0.5, pooled_high + 0.5
    # A sentinel such as 99999 would squeeze everything else into one bin. Then
    # show the reference range with half its width on each side.
    low, high = np.quantile(reference, [0.005, 0.995])
    if high > low and pooled_high - pooled_low > 5 * (high - low):
        margin = 0.5 * (high - low)
        pooled_low, pooled_high = max(pooled_low, low - margin), min(pooled_high, high + margin)
    outside = [(v < pooled_low) | (v > pooled_high) for v in (reference, current)]
    clipped = bool(max(mask.mean() for mask in outside) > 0.006)
    bins = int(np.clip(np.sqrt(min(len(reference), len(current))), 8, 32))
    edges = np.linspace(pooled_low, pooled_high, bins + 1)
    # Values beyond the plotted range are counted in the first and last bin.
    shares = [
        (np.histogram(np.clip(v, pooled_low, pooled_high), bins=edges)[0] / len(v)).tolist()
        for v in (reference, current)
    ]
    return Distribution(kind="histogram", edges=edges.tolist(), reference=shares[0], current=shares[1], clipped=clipped)


def _measure_numeric(work: _Work, reference: np.ndarray, current: np.ndarray, config: DriftConfig) -> None:
    result = work.result
    n, m = len(reference), len(current)
    edges = metrics.reference_bins(reference, config.bins)
    counts_a, counts_b = metrics.bin_counts(reference, edges), metrics.bin_counts(current, edges)
    result.psi = metrics.population_stability_index(counts_a, counts_b)
    result.psi_noise_floor = metrics.psi_noise_floor(len(counts_a), n, m)
    result.js_divergence = metrics.jensen_shannon_divergence(counts_a, counts_b)
    statistic, distance = metrics.distances(reference, current)
    result.wasserstein = finite(distance)
    # A constant reference has no spread of its own; use the pooled spread.
    spread = metrics.robust_spread(reference) or float(np.concatenate([reference, current]).std(ddof=1))
    result.wasserstein_normalized = finite((result.wasserstein or 0.0) / spread) if spread > 0 else 0.0

    p_value, method = metrics.ks_p_value(statistic, n, m)
    work.primary = StatTest(
        name="Kolmogorov–Smirnov", statistic=statistic, p_value=p_value, method=method, limitation=_KS_NOTE
    )
    result.tests = [work.primary]
    work.p_value = p_value

    difference, low, high = metrics.mean_difference_interval(reference, current)
    q1, median, q3 = np.quantile(reference, [0.25, 0.5, 0.75])
    result.summary = {
        "reference_mean": finite(reference.mean()),
        "current_mean": finite(current.mean()),
        "mean_difference": finite(difference),
        "mean_difference_low": finite(low),
        "mean_difference_high": finite(high),
        "reference_median": finite(median),
        "current_median": finite(np.median(current)),
        "reference_std": finite(reference.std(ddof=1)),
        "current_std": finite(current.std(ddof=1)),
        "reference_q1": finite(q1),
        "reference_q3": finite(q3),
        "reference_share_above_q3": finite(np.mean(reference > q3)),
        "current_share_above_q3": finite(np.mean(current > q3)),
        "reference_share_below_q1": finite(np.mean(reference < q1)),
        "current_share_below_q1": finite(np.mean(current < q1)),
    }
    result.distribution = _plot_histogram(reference, current)


def _rare_categories(counts_a: np.ndarray, counts_b: np.ndarray) -> np.ndarray:
    """Categories to pool so that the chi-square approximation holds.

    Takes every category whose expected count in the smaller sample is below
    5, then the next smallest ones until the pool itself reaches 5.
    """
    n, m = counts_a.sum(), counts_b.sum()
    expected = (counts_a + counts_b) / (n + m) * min(n, m)
    pooled: np.ndarray = expected < 5
    if pooled.any():
        for position in np.argsort(expected, kind="stable"):
            if expected[pooled].sum() >= 5 or (~pooled).sum() <= 1:
                break
            pooled[position] = True
    return pooled


def _measure_categorical(work: _Work, reference: pd.Series, current: pd.Series, config: DriftConfig) -> None:
    """``reference`` and ``current`` map each category to its count."""
    result = work.result
    n, m = int(reference.sum()), int(current.sum())
    unseen = current[~current.index.isin(reference.index)]
    result.unseen_categories = [str(clip_text(v, 60)) for v in unseen.index[:20]]
    result.unseen_fraction = float(unseen.sum() / m)
    result.vanished_categories = [
        str(clip_text(v, 60)) for v in reference.index[~reference.index.isin(current.index)][:20]
    ]

    combined = pd.DataFrame({"a": reference, "b": current}).fillna(0)
    combined["total"] = combined["a"] / n + combined["b"] / m
    combined = combined.sort_values("total", ascending=False, kind="stable")
    head = combined.head(config.max_categories)
    counts_a, counts_b = head["a"].to_numpy(), head["b"].to_numpy()
    labels = [str(clip_text(v, 60)) for v in head.index]
    if len(combined) > len(head):
        rest = combined.iloc[len(head) :]
        counts_a, counts_b = np.append(counts_a, rest["a"].sum()), np.append(counts_b, rest["b"].sum())
        labels.append(OTHER)

    pooled = _rare_categories(counts_a, counts_b)
    grouped_a, grouped_b = counts_a, counts_b
    if pooled.any():
        grouped_a = np.append(counts_a[~pooled], counts_a[pooled].sum())
        grouped_b = np.append(counts_b[~pooled], counts_b[pooled].sum())

    result.psi = metrics.population_stability_index(grouped_a, grouped_b)
    result.psi_noise_floor = metrics.psi_noise_floor(len(grouped_a), n, m)
    result.js_divergence = metrics.jensen_shannon_divergence(counts_a, counts_b)
    result.share_moved = metrics.share_moved(grouped_a, grouped_b)
    if result.role == "label":
        # Losing half of the 2% fraud cases moves 1% of the rows and ruins the model.
        shares = metrics.proportions(grouped_a) / metrics.proportions(grouped_b)
        result.class_ratio = float(np.maximum(shares, 1 / shares).max())
    test = metrics.chi_square_homogeneity(grouped_a, grouped_b)
    usable = test.degrees_of_freedom == 0 or test.assumptions_met
    work.primary = StatTest(
        name="Chi-square homogeneity",
        statistic=test.statistic,
        p_value=test.p_value if usable else None,
        degrees_of_freedom=test.degrees_of_freedom,
        method="Pearson, rare categories pooled" if pooled.any() else "Pearson",
        applicable=usable,
        limitation=_CHI_NOTE
        if usable
        else f"Not used: the smallest expected count is {test.min_expected:.1f}, too low for this test.",
    )
    result.tests = [work.primary]
    work.p_value = work.primary.p_value
    if len(unseen):
        # The chi-square test spreads its attention over all categories. This one
        # asks only about the most frequent new one, corrected for their number.
        count = int(unseen.iloc[0])
        p_new = min(1.0, len(combined) * metrics.new_category_p_value(count, n, m))
        result.tests.append(
            StatTest(name="New category", statistic=float(count), p_value=p_new, method="exact", limitation=_NEW_NOTE)
        )
        # Two questions were asked, so the better answer counts double.
        work.p_value = min(1.0, 2 * min(p_new, work.p_value if work.p_value is not None else 1.0))

    top = list(range(min(len(labels), 15)))
    result.distribution = Distribution(
        kind="categories",
        labels=[labels[i] for i in top] + ([OTHER] if len(labels) > 15 else []),
        reference=[float(counts_a[i] / n) for i in top]
        + ([float(counts_a[15:].sum() / n)] if len(labels) > 15 else []),
        current=[float(counts_b[i] / m) for i in top] + ([float(counts_b[15:].sum() / m)] if len(labels) > 15 else []),
    )


def _comparable(reference: ColumnData, current: ColumnData, config: DriftConfig) -> str | None:
    """Why this pair of columns cannot be compared, if it cannot."""
    a, b = reference.logical_type, current.logical_type
    if reference.schema.all_missing or current.schema.all_missing:
        return "One side has no values at all."
    if LogicalType.UNSUPPORTED in (a, b):
        return "The column type is not supported."
    if a is not b and not (a.is_numeric and b.is_numeric):
        return f"The type changed from {a.value} to {b.value}, so the values are not comparable."
    if a is LogicalType.DATETIME:
        return "Dates move forward by nature. Use a freshness rule instead."
    if a is LogicalType.STRING:
        for column in (reference, current):
            present = int(column.usable.sum())
            if present >= config.min_samples and column.distinct_count() > config.identifier_ratio * present:
                return "Almost every value is different (identifier or free text)."
    if a is LogicalType.INTEGER and b is LogicalType.INTEGER:
        dense = []
        for column in (reference, current):
            values = column.numeric[column.usable]
            distinct = column.distinct_count()
            # Allow some repeats: an identifier with duplicates is still an identifier.
            dense.append(
                len(values) >= config.min_samples
                and distinct >= config.identifier_ratio * len(values)
                and values.max() - values.min() + 1 <= 1.5 * distinct
            )
        if all(dense):
            return "The values are consecutive row numbers or identifiers."
    return None


def _measure(
    reference: ColumnData, current: ColumnData, role: str, config: DriftConfig, placeholders: tuple[int, int]
) -> _Work:
    numeric = reference.logical_type.is_numeric
    result = FeatureDrift(
        feature=reference.name,
        role="label" if role == "label" else "feature",
        kind="numeric" if numeric else "categorical",
        classification=DriftClass.NONE,
        severity=Severity.INFORMATIONAL,
        reference_size=0,
        current_size=0,
        missingness=_missingness(reference, current, placeholders),
    )
    work = _Work(result)
    if numeric:
        a = reference.numeric[reference.usable]
        b = current.numeric[current.usable]
        result.infinite_values = int(np.isinf(a).sum() + np.isinf(b).sum())
        a, b = a[np.isfinite(a)], b[np.isfinite(b)]
        result.reference_size, result.current_size = len(a), len(b)
        if min(len(a), len(b)) < config.min_samples:
            return work
        distinct = np.union1d(np.unique(a), np.unique(b))
        if len(distinct) <= config.discrete_max_unique:
            result.treated_as_discrete = True
            counts = [
                pd.Series({f"{v:g}": int(c) for v, c in zip(*np.unique(x, return_counts=True), strict=True)})
                for x in (a, b)
            ]
            _measure_categorical(work, counts[0], counts[1], config)
            result.wasserstein = finite(metrics.wasserstein_distance(a, b))
            result.summary = {"reference_mean": finite(a.mean()), "current_mean": finite(b.mean())}
        else:
            _measure_numeric(work, a, b, config)
    else:
        counts_a, counts_b = reference.value_counts, current.value_counts
        result.reference_size, result.current_size = int(counts_a.sum()), int(counts_b.sum())
        if min(result.reference_size, result.current_size) < config.min_samples:
            return work
        _measure_categorical(work, counts_a, counts_b, config)
    return work


def _classify(work: _Work, config: DriftConfig) -> None:
    result = work.result
    if min(result.reference_size, result.current_size) < config.min_samples:
        result.classification = DriftClass.INSUFFICIENT
        result.reasons = [
            f"Only {result.reference_size:,} reference and {result.current_size:,} current values are usable; "
            f"at least {config.min_samples:,} are needed on each side."
        ]
        result.severity = _SEVERITY[result.classification]
        return

    psi = result.psi or 0.0
    floor = result.psi_noise_floor or 0.0
    distance = result.wasserstein_normalized or 0.0
    reasons: list[str] = []
    level = 0
    for name, value, minor, major, credible in (
        ("PSI", psi, config.psi_potential, config.psi_significant, psi > floor),
        (
            "Normalised Wasserstein distance", distance,
            config.wasserstein_potential, config.wasserstein_significant, True,
        ),
        (
            "Share of rows that moved to another category", result.share_moved or 0.0,
            config.moved_potential, config.moved_significant, True,
        ),
        (
            "Largest factor by which the share of a class changed", result.class_ratio or 1.0,
            config.class_ratio_potential, config.class_ratio_significant, True,
        ),
    ):  # fmt: skip
        if value >= minor and credible:
            reached = 2 if value >= major else 1
            level = max(level, reached)
            limit = major if reached == 2 else minor
            reasons.append(f"{name} is {value:.3f}, at or above the configured threshold of {limit:g}.")
        elif value >= minor:
            reasons.append(
                f"{name} is {value:.3f}, but sampling noise alone can reach {floor:.3f} with samples of this size."
            )
    if result.unseen_fraction >= config.unseen_potential and result.unseen_fraction > 0:
        level = max(level, 1)
        reasons.append(
            f"{_percent(result.unseen_fraction)} of current values belong to categories the reference never had."
        )

    q_value = work.primary.q_value if work.primary else None
    if q_value is None:
        # No valid test: a visible effect stays "potential", never "significant".
        result.classification = DriftClass.POTENTIAL if level else DriftClass.INSUFFICIENT
        reasons.append("No hypothesis test applies to these counts, so the change cannot be confirmed statistically.")
    elif q_value <= config.alpha:
        result.classification = [DriftClass.NONE, DriftClass.POTENTIAL, DriftClass.SIGNIFICANT][level]
        reasons.append(f"The change is statistically detectable (adjusted p {format_p(q_value)}).")
        if level == 0:
            reasons.append("Its size is below every configured threshold, so it is not treated as drift.")
    else:
        # However large it looks, a difference that chance explains is not drift.
        # Small samples differ a lot by chance.
        result.classification = DriftClass.NONE
        reasons.append(f"The change is not statistically detectable (adjusted p {format_p(q_value)}).")
        if level:
            reasons.append("Samples of this size often differ this much by chance. Compare more rows to be sure.")
    result.severity = _SEVERITY[result.classification]
    result.reasons = reasons


def format_p(value: float) -> str:
    return "< 0.0001" if value < 0.0001 else f"= {value:.4f}"


def _classify_missingness(columns: list[tuple[str, Missingness]], config: DriftConfig) -> list[str]:
    adjusted = metrics.benjamini_hochberg(np.array([missing.p_value for _, missing in columns]))
    drifted = []
    for (name, missing), q_value in zip(columns, adjusted, strict=True):
        missing.q_value = float(q_value)
        size = abs(missing.difference)
        if q_value <= config.alpha and size >= config.missingness_potential:
            missing.classification = (
                DriftClass.SIGNIFICANT if size >= config.missingness_significant else DriftClass.POTENTIAL
            )
            drifted.append(name)
    return drifted


def _relationship_changes(
    reference: Table,
    current: Table,
    names: list[str],
    target: str | None,
    config: DriftConfig,
    fillers: dict[str, tuple[list[Placeholder], list[Placeholder]]],
) -> tuple[list[RelationshipChange], int]:
    # The label first, so that it is among the columns compared in a very wide table.
    names = sorted(names, key=lambda name: name != target)
    pairs = compare_relationships(
        names,
        lambda name: as_missing(reference.load(name), fillers[name][0])[0],
        lambda name: as_missing(current.load(name), fillers[name][1])[0],
    )
    # Whether the label still depends on the features as before is a question of
    # its own, and the one a model cares about most. It gets its own correction,
    # and the two groups share the error rate, so false alarms do not increase.
    p_values = np.array([p.p_value for p in pairs])
    with_label = np.array([target in (p.a, p.b) for p in pairs], dtype=bool)
    groups = [group for group in (with_label, ~with_label) if group.any()]
    adjusted = np.zeros(len(pairs))
    for group in groups:
        adjusted[group] = np.minimum(1.0, metrics.benjamini_hochberg(p_values[group]) * len(groups))
    found = []
    for pair, q_value in zip(pairs, adjusted, strict=True):
        size = abs(pair.after - pair.before)
        if q_value > config.alpha or size < config.relationship_potential:
            continue
        kind = DriftClass.SIGNIFICANT if size >= config.relationship_significant else DriftClass.POTENTIAL
        found.append(
            RelationshipChange(
                a=pair.a, b=pair.b, a_level=pair.a_level, b_level=pair.b_level, reference=pair.before,
                current=pair.after, difference=pair.after - pair.before, p_value=pair.p_value, q_value=float(q_value),
                classification=kind, severity=_SEVERITY[kind],
            )
        )  # fmt: skip
    return sorted(found, key=lambda r: (-abs(r.difference), r.a, r.b)), len(pairs)


def compare_tables(
    reference: Table,
    current: Table,
    config: DriftConfig | None = None,
    target_column: str | None = None,
) -> DriftResult:
    config = config or DriftConfig()
    works: list[_Work] = []
    skipped: list[NotCompared] = []
    fillers: dict[str, tuple[list[Placeholder], list[Placeholder]]] = {}
    for name in reference.column_names:
        if not current.has(name):
            continue
        a, b = reference.load(name), current.load(name)
        fillers[name] = certain_placeholders(a), certain_placeholders(b)
        (a, hidden_a), (b, hidden_b) = as_missing(a, fillers[name][0]), as_missing(b, fillers[name][1])
        hidden = (hidden_a, hidden_b)
        reason = _comparable(a, b, config)
        if reason:
            skipped.append(NotCompared(column=name, reason=reason, missingness=_missingness(a, b, hidden)))
            continue
        works.append(_measure(a, b, "label" if name == target_column else "feature", config, hidden))

    # The label answers a question of its own, so it is not adjusted for the features.
    for role in ("feature", "label"):
        tested = [w for w in works if w.p_value is not None and w.result.role == role]
        adjusted = metrics.benjamini_hochberg(np.array([w.p_value for w in tested]))
        for work, q_value in zip(tested, adjusted, strict=True):
            assert work.primary is not None
            work.primary.q_value = float(q_value)
    for work in works:
        _classify(work, config)
    missingness = _classify_missingness(
        [(w.result.feature, w.result.missingness) for w in works] + [(n.column, n.missingness) for n in skipped], config
    )

    relationships, compared = (
        _relationship_changes(reference, current, [w.result.feature for w in works], target_column, config, fillers)
        if config.relationships
        else ([], 0)
    )

    features = [w.result for w in works if w.result.role == "feature"]
    label = next((w.result for w in works if w.result.role == "label"), None)

    def names(kind: DriftClass) -> list[str]:
        return [f.feature for f in features if f.classification is kind]

    significant, potential, insufficient = (
        names(DriftClass.SIGNIFICANT), names(DriftClass.POTENTIAL), names(DriftClass.INSUFFICIENT)
    )  # fmt: skip
    broken = {r.classification for r in relationships}
    if significant or DriftClass.SIGNIFICANT in broken:
        overall = DriftClass.SIGNIFICANT
    elif potential or broken:
        overall = DriftClass.POTENTIAL
    elif not features or len(insufficient) == len(features):
        overall = DriftClass.INSUFFICIENT
    else:
        overall = DriftClass.NONE
    evaluated = len(features) - len(insufficient)
    results: list[Any] = sorted(
        (w.result for w in works),
        key=lambda f: (f.severity.rank, -(f.psi or 0.0), f.feature),
    )
    return DriftResult(
        classification=overall,
        compared_features=len(features),
        significant_features=significant,
        potential_features=potential,
        insufficient_features=insufficient,
        drifted_share=(len(significant) + len(potential)) / evaluated if evaluated else 0.0,
        label_shift=label.classification if label else None,
        schema_changes=compare_schemas(reference.columns, current.columns),
        missingness_drift=missingness,
        features=results,
        not_compared=skipped,
        reference_rows=reference.num_rows,
        current_rows=current.num_rows,
        relationships=relationships,
        compared_relationships=compared,
    )
