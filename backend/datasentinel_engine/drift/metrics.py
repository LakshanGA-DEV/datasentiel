"""Distance measures and hypothesis tests, written from their definitions.

SciPy supplies only special functions (chi-square, Kolmogorov and normal tail
probabilities). The test suite compares every function here with SciPy's own
implementation and with results worked out by hand.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import special

FloatArray = np.ndarray

#: Above this many samples per side, the KS p-value uses the asymptotic law.
EXACT_KS_LIMIT = 1_000


def proportions(counts: FloatArray) -> FloatArray:
    """Counts to proportions with half a pseudo-count per bin.

    An empty bin would make PSI infinite. Adding 0.5 (the Jeffreys prior)
    avoids that, and its influence fades as the sample grows, unlike a fixed
    epsilon.
    """
    counts = np.asarray(counts, dtype=float)
    return (counts + 0.5) / (counts.sum() + 0.5 * len(counts))


def population_stability_index(reference_counts: FloatArray, current_counts: FloatArray) -> float:
    """PSI = sum((p - q) * ln(p / q)). Zero when identical, no upper bound."""
    p, q = proportions(reference_counts), proportions(current_counts)
    return float(np.sum((p - q) * np.log(p / q)))


def psi_noise_floor(bins: int, n: int, m: int, confidence: float = 0.95) -> float:
    """PSI that pure sampling noise stays below with the given confidence.

    Under "no change", PSI / (1/n + 1/m) is approximately chi-square with
    ``bins - 1`` degrees of freedom (Yurdakul, 2018).
    """
    if bins < 2:
        return 0.0
    return float(special.chdtri(bins - 1, 1 - confidence) * (1 / n + 1 / m))


def jensen_shannon_divergence(reference_counts: FloatArray, current_counts: FloatArray) -> float:
    """Jensen-Shannon *divergence* in bits: 0 = identical, 1 = disjoint.

    (``scipy.spatial.distance.jensenshannon`` returns its square root.)
    """
    p = np.asarray(reference_counts, dtype=float) / np.sum(reference_counts)
    q = np.asarray(current_counts, dtype=float) / np.sum(current_counts)
    middle = (p + q) / 2

    def relative_entropy(a: FloatArray) -> float:
        used = a > 0
        return float(np.sum(a[used] * np.log2(a[used] / middle[used])))

    return max(0.0, min(1.0, (relative_entropy(p) + relative_entropy(q)) / 2))


def _cdf_difference(reference: FloatArray, current: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Pooled sorted values and F_ref - F_cur just after each of them."""
    reference, current = np.sort(reference), np.sort(current)
    pooled = np.concatenate([reference, current])
    pooled.sort(kind="stable")
    difference = np.searchsorted(reference, pooled, side="right") / len(reference) - np.searchsorted(
        current, pooled, side="right"
    ) / len(current)
    return pooled, difference


def ks_statistic(reference: FloatArray, current: FloatArray) -> float:
    """Largest vertical gap between the two empirical distribution functions."""
    return distances(reference, current)[0]


def ks_p_value(statistic: float, n: int, m: int) -> tuple[float, str]:
    """P-value of the two-sided two-sample KS test, and how it was computed."""
    if statistic <= 0:
        return 1.0, "exact"
    if max(n, m) <= EXACT_KS_LIMIT:
        return _ks_exact(statistic, n, m), "exact"
    effective = n * m / (n + m)
    # Stephens' correction makes the limit law accurate at moderate sizes.
    root = np.sqrt(effective)
    return float(special.kolmogorov((root + 0.12 + 0.11 / root) * statistic)), "asymptotic"


def _ks_exact(statistic: float, n: int, m: int) -> float:
    """Count lattice paths from (0,0) to (n,m) that stay inside the KS band.

    Every ordering of the pooled sample is equally likely when nothing has
    changed. Each ordering is a path; the test statistic is below ``statistic``
    when the path keeps |i/n - j/m| < statistic. Rows are rescaled as they
    grow, so the counts do not overflow.
    """
    j = np.arange(m + 1)
    tolerance = 1e-9
    row = (j / m < statistic - tolerance).astype(float)
    row = np.cumprod(row)  # Once a path leaves the band it is gone.
    log_scale = 0.0
    for i in range(1, n + 1):
        inside = np.abs(i / n - j / m) < statistic - tolerance
        # Inside the band, new[j] = old[j] + new[j-1], a running sum. The band
        # is one contiguous interval, so nothing is carried across a gap.
        row = np.cumsum(np.where(inside, row, 0.0)) * inside
        peak = row.max()
        if peak == 0:
            return 1.0
        row /= peak
        log_scale += np.log(peak)
    if row[m] <= 0:
        return 1.0
    log_total = special.gammaln(n + m + 1) - special.gammaln(n + 1) - special.gammaln(m + 1)
    return float(np.clip(1.0 - np.exp(np.log(row[m]) + log_scale - log_total), 0.0, 1.0))


def wasserstein_distance(reference: FloatArray, current: FloatArray) -> float:
    """Area between the two empirical distribution functions.

    Reads as the average distance values had to move, in the column's unit.
    """
    return distances(reference, current)[1]


def distances(reference: FloatArray, current: FloatArray) -> tuple[float, float]:
    """KS statistic and Wasserstein distance from one pass: sorting is the slow part of both."""
    pooled, difference = _cdf_difference(reference, current)
    gaps = np.abs(difference)
    return float(np.max(gaps)), float(np.sum(gaps[:-1] * np.diff(pooled)))


def robust_spread(values: FloatArray) -> float:
    """Standard deviation after pulling far outliers in to 3 IQRs beyond the quartiles.

    A handful of placeholders such as 99999 would otherwise inflate the unit in
    which every movement is measured, and hide it.
    """
    q1, q3 = np.quantile(values, [0.25, 0.75])
    if q3 > q1:
        reach = 3 * (q3 - q1)
        values = np.clip(values, q1 - reach, q3 + reach)
    return float(values.std(ddof=1))


def share_moved(reference_counts: FloatArray, current_counts: FloatArray) -> float:
    """Total variation distance: the smallest share of rows that must change
    category to turn one mix into the other. 0 = same mix, 1 = nothing shared."""
    p = np.asarray(reference_counts, dtype=float) / np.sum(reference_counts)
    q = np.asarray(current_counts, dtype=float) / np.sum(current_counts)
    return float(np.abs(p - q).sum() / 2)


def new_category_p_value(count: int, n: int, m: int) -> float:
    """Chance that ``count`` equal values all land in the current sample.

    Exact: when nothing changed, every split of the pooled rows into samples of
    ``n`` and ``m`` is equally likely.
    """
    if count > m:
        return 0.0
    k = np.arange(count)
    return float(np.exp(np.sum(np.log((m - k) / (n + m - k)))))


@dataclass(frozen=True)
class ChiSquare:
    statistic: float
    degrees_of_freedom: int
    p_value: float
    #: Smallest expected count and share of cells with an expected count >= 5.
    min_expected: float
    share_expected_5: float

    @property
    def assumptions_met(self) -> bool:
        """Cochran's rule: no expected count below 1, at least 80% above 5."""
        return self.min_expected >= 1 and self.share_expected_5 >= 0.8


def chi_square_homogeneity(reference_counts: FloatArray, current_counts: FloatArray) -> ChiSquare:
    """Pearson chi-square test that two rows of counts share one distribution."""
    observed = np.array([reference_counts, current_counts], dtype=float)
    observed = observed[:, observed.sum(axis=0) > 0]
    if observed.shape[1] < 2:
        return ChiSquare(0.0, 0, 1.0, float(observed.min(initial=0)), 1.0)
    expected = observed.sum(axis=1, keepdims=True) * observed.sum(axis=0) / observed.sum()
    statistic = float(np.sum((observed - expected) ** 2 / expected))
    dof = observed.shape[1] - 1
    return ChiSquare(
        statistic=statistic,
        degrees_of_freedom=dof,
        p_value=float(special.chdtrc(dof, statistic)),
        min_expected=float(expected.min()),
        share_expected_5=float(np.mean(expected >= 5)),
    )


def two_proportion_z(successes_a: int, n: int, successes_b: int, m: int) -> tuple[float, float]:
    """Pooled two-proportion z-test. Returns the z statistic and its p-value."""
    pooled = (successes_a + successes_b) / (n + m)
    variance = pooled * (1 - pooled) * (1 / n + 1 / m)
    if variance == 0:
        return 0.0, 1.0
    z = (successes_b / m - successes_a / n) / np.sqrt(variance)
    return float(z), float(2 * special.ndtr(-abs(z)))


def newcombe_interval(
    successes_a: int, n: int, successes_b: int, m: int, confidence: float = 0.95
) -> tuple[float, float]:
    """Newcombe's interval for a difference of proportions (b - a)."""
    z = special.ndtri(0.5 + confidence / 2)

    def wilson(x: int, size: int) -> tuple[float, float, float]:
        p = x / size
        centre = (p + z**2 / (2 * size)) / (1 + z**2 / size)
        half = z * np.sqrt(p * (1 - p) / size + z**2 / (4 * size**2)) / (1 + z**2 / size)
        return p, centre - half, centre + half

    a, a_low, a_high = wilson(successes_a, n)
    b, b_low, b_high = wilson(successes_b, m)
    difference = b - a
    return (
        float(difference - np.hypot(b - b_low, a_high - a)),
        float(difference + np.hypot(b_high - b, a - a_low)),
    )


def mean_difference_interval(
    reference: FloatArray, current: FloatArray, confidence: float = 0.95
) -> tuple[float, float, float]:
    """Welch confidence interval for mean(current) - mean(reference)."""
    n, m = len(reference), len(current)
    difference = float(current.mean() - reference.mean())
    a, b = reference.var(ddof=1) / n, current.var(ddof=1) / m
    if a + b == 0:
        return difference, difference, difference
    dof = (a + b) ** 2 / (a**2 / (n - 1) + b**2 / (m - 1))
    half = float(special.stdtrit(dof, 0.5 + confidence / 2) * np.sqrt(a + b))
    return difference, difference - half, difference + half


def benjamini_hochberg(p_values: FloatArray) -> FloatArray:
    """Adjusted p-values (q-values) that control the false discovery rate."""
    p = np.asarray(p_values, dtype=float)
    if len(p) == 0:
        return p
    order = np.argsort(p, kind="stable")
    scaled = p[order] * len(p) / np.arange(1, len(p) + 1)
    # Each q-value is the smallest scaled value at its rank or any later one.
    adjusted = np.minimum.accumulate(scaled[::-1])[::-1]
    result = np.empty_like(p)
    result[order] = np.minimum(adjusted, 1.0)
    return result


def reference_bins(reference: FloatArray, bins: int) -> FloatArray:
    """Interior bin edges at reference quantiles, open-ended on both sides.

    Repeated quantiles (spikes such as many zeros) collapse into one edge. A
    constant reference gets edges on both sides of its value, so any movement
    away from it lands in another bin.
    """
    edges = np.unique(np.quantile(reference, np.linspace(0, 1, bins + 1)[1:-1]))
    if len(edges) == 1:
        edges = np.array([edges[0], np.nextafter(edges[0], np.inf)])
    return edges


def bin_counts(values: FloatArray, edges: FloatArray) -> FloatArray:
    """Counts in (-inf, e0), [e0, e1), ..., [ek, inf)."""
    return np.bincount(np.searchsorted(edges, values, side="right"), minlength=len(edges) + 1)
