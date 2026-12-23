"""The statistics are checked three ways: results worked out by hand, SciPy's
own implementations, and simulations with a known truth. None of these share
code with the implementation under test.
"""

from __future__ import annotations

from math import comb, log

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy import stats
from scipy.spatial.distance import jensenshannon

from datasentinel_engine.drift import metrics

SIZES = [(3, 4), (5, 7), (20, 20), (60, 35), (400, 250), (1000, 1000)]


def draw(n: int, m: int, seed: int = 0, shift: float = 0.2) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng([seed, n, m])
    return rng.normal(size=n), rng.normal(shift, 1.2, size=m)


# ---------------------------------------------------------------- by hand


def test_psi_by_hand():
    # Large counts make the half-count smoothing negligible.
    # p = (.5, .5), q = (.75, .25): PSI = -.25 ln(2/3) + .25 ln(2)
    expected = -0.25 * log(0.5 / 0.75) + 0.25 * log(0.5 / 0.25)
    assert metrics.population_stability_index([5e8, 5e8], [7.5e8, 2.5e8]) == pytest.approx(expected, abs=1e-8)


def test_psi_smoothing_by_hand():
    # (0+.5)/(10+1) and (10+.5)/(10+1) against the mirror image.
    p, q = 0.5 / 11, 10.5 / 11
    assert metrics.population_stability_index([0, 10], [10, 0]) == pytest.approx(2 * (q - p) * log(q / p))


def test_ks_by_hand():
    # F_ref steps at 1,2,3,4; F_cur at 3,4,5,6. Largest gap is 2/4 at x=2.
    assert metrics.ks_statistic(np.array([1, 2, 3, 4.0]), np.array([3, 4, 5, 6.0])) == 0.5


def test_exact_ks_p_value_by_enumeration():
    # Only 2 of the C(6,3) = 20 orderings separate two samples of three completely.
    p_value, method = metrics.ks_p_value(1.0, 3, 3)
    assert method == "exact"
    assert p_value == pytest.approx(2 / comb(6, 3))


def test_wasserstein_by_hand():
    # A pure shift moves every value by the same distance.
    values = np.array([0.0, 1.0, 5.0, 9.0])
    assert metrics.wasserstein_distance(values, values + 2.5) == pytest.approx(2.5)
    # Half of the mass moves by 10.
    assert metrics.wasserstein_distance(np.array([0.0, 0.0]), np.array([0.0, 10.0])) == pytest.approx(5.0)


def test_jensen_shannon_limits():
    assert metrics.jensen_shannon_divergence([3, 7], [30, 70]) == pytest.approx(0, abs=1e-15)
    assert metrics.jensen_shannon_divergence([10, 0], [0, 10]) == pytest.approx(1)


def test_chi_square_by_hand():
    # Expected counts are all 15: chi2 = 4 * 25 / 15.
    result = metrics.chi_square_homogeneity([10, 20], [20, 10])
    assert result.statistic == pytest.approx(100 / 15)
    assert result.degrees_of_freedom == 1


def test_benjamini_hochberg_by_hand():
    # Scaled: .04, .04, .04, .05 -> already monotone after the cumulative minimum.
    adjusted = metrics.benjamini_hochberg(np.array([0.01, 0.02, 0.03, 0.05]))
    assert adjusted == pytest.approx([0.04, 0.04, 0.04, 0.05])


# ------------------------------------------------------------ against SciPy


@pytest.mark.parametrize(("n", "m"), SIZES)
@pytest.mark.parametrize("seed", range(3))
def test_ks_matches_scipy_exact(n, m, seed):
    a, b = draw(n, m, seed)
    reference = stats.ks_2samp(a, b, method="exact")
    statistic = metrics.ks_statistic(a, b)
    assert statistic == pytest.approx(reference.statistic, abs=1e-12)
    assert metrics.ks_p_value(statistic, n, m)[0] == pytest.approx(reference.pvalue, rel=1e-6, abs=1e-10)


@pytest.mark.parametrize("shift", [0.0, 0.03, 0.06])
def test_ks_asymptotic_matches_scipy(shift):
    a, b = draw(6000, 4000, shift=shift)
    reference = stats.ks_2samp(a, b, method="asymp")
    p_value, method = metrics.ks_p_value(metrics.ks_statistic(a, b), 6000, 4000)
    assert method == "asymptotic"
    assert p_value == pytest.approx(reference.pvalue, rel=0.1, abs=1e-3)


@pytest.mark.parametrize(("n", "m"), SIZES)
def test_wasserstein_matches_scipy(n, m):
    a, b = draw(n, m)
    assert metrics.wasserstein_distance(a, b) == pytest.approx(stats.wasserstein_distance(a, b))


@pytest.mark.parametrize("seed", range(5))
def test_jensen_shannon_matches_scipy(seed):
    rng = np.random.default_rng(seed)
    a, b = rng.integers(0, 50, 12), rng.integers(1, 50, 12)
    assert metrics.jensen_shannon_divergence(a, b) == pytest.approx(jensenshannon(a, b, base=2) ** 2)


@pytest.mark.parametrize("seed", range(5))
def test_chi_square_matches_scipy(seed):
    rng = np.random.default_rng(seed)
    table = rng.integers(3, 60, (2, 6))
    reference = stats.chi2_contingency(table, correction=False)
    result = metrics.chi_square_homogeneity(table[0], table[1])
    assert result.statistic == pytest.approx(reference.statistic)
    assert result.p_value == pytest.approx(reference.pvalue)
    assert result.min_expected == pytest.approx(reference.expected_freq.min())


@pytest.mark.parametrize("seed", range(5))
def test_benjamini_hochberg_matches_scipy(seed):
    p = np.random.default_rng(seed).random(25) ** 3
    assert metrics.benjamini_hochberg(p) == pytest.approx(stats.false_discovery_control(p))


def test_mean_interval_matches_scipy():
    a, b = draw(80, 45)
    interval = stats.ttest_ind(b, a, equal_var=False).confidence_interval(0.95)
    _, low, high = metrics.mean_difference_interval(a, b)
    assert (low, high) == pytest.approx((interval.low, interval.high))


def test_two_proportion_test_matches_chi_square():
    # z squared equals the uncorrected 2x2 chi-square statistic.
    z, p_value = metrics.two_proportion_z(30, 200, 55, 240)
    reference = stats.chi2_contingency([[30, 170], [55, 185]], correction=False)
    assert z**2 == pytest.approx(reference.statistic)
    assert p_value == pytest.approx(reference.pvalue)


def test_newcombe_published_example():
    # Newcombe (1998), example (a), method 10: 56/70 - 48/80, interval .0524 to .3339.
    low, high = metrics.newcombe_interval(48, 80, 56, 70)
    assert (round(low, 4), round(high, 4)) == (0.0524, 0.3339)


# --------------------------------------------------------------- simulation


def test_psi_noise_floor_covers_95_percent_of_null_samples():
    """The floor must hold in simulation, not just on paper."""
    rng = np.random.default_rng(11)
    n, m, trials = 800, 600, 1500
    below = 0
    for _ in range(trials):
        reference, current = rng.normal(size=n), rng.normal(size=m)
        edges = metrics.reference_bins(reference, 10)
        psi = metrics.population_stability_index(
            metrics.bin_counts(reference, edges), metrics.bin_counts(current, edges)
        )
        below += psi <= metrics.psi_noise_floor(10, n, m)
    assert 0.93 <= below / trials <= 0.97


def test_ks_false_alarm_rate_is_nominal():
    rng = np.random.default_rng(12)
    alarms = 0
    for _ in range(1000):
        statistic = metrics.ks_statistic(rng.normal(size=1500), rng.normal(size=1200))
        alarms += metrics.ks_p_value(statistic, 1500, 1200)[0] <= 0.05
    assert 0.03 <= alarms / 1000 <= 0.07


# ---------------------------------------------------------------- properties

counts = st.lists(st.integers(0, 10_000), min_size=2, max_size=30).filter(lambda c: sum(c) > 0)
samples = st.lists(st.floats(-1e6, 1e6), min_size=2, max_size=60).map(np.array)


@given(counts, st.data())
@settings(max_examples=150)
def test_divergences_are_symmetric_and_bounded(a, data):
    b = data.draw(st.lists(st.integers(0, 10_000), min_size=len(a), max_size=len(a)).filter(lambda c: sum(c) > 0))
    psi = metrics.population_stability_index(a, b)
    jsd = metrics.jensen_shannon_divergence(a, b)
    assert psi >= -1e-12
    assert np.isfinite(psi)
    assert 0 <= jsd <= 1
    assert psi == pytest.approx(metrics.population_stability_index(b, a), abs=1e-9)
    assert jsd == pytest.approx(metrics.jensen_shannon_divergence(b, a), abs=1e-9)
    assert metrics.population_stability_index(a, a) == 0


@given(samples, samples)
@settings(max_examples=150)
def test_sample_distances_match_scipy_even_with_ties(a, b):
    a, b = np.round(a, -4), np.round(b, -4)
    reference = stats.ks_2samp(a, b, method="asymp")
    assert metrics.ks_statistic(a, b) == pytest.approx(reference.statistic, abs=1e-12)
    assert metrics.wasserstein_distance(a, b) == pytest.approx(stats.wasserstein_distance(a, b), abs=1e-3)
    p_value, _ = metrics.ks_p_value(metrics.ks_statistic(a, b), len(a), len(b))
    assert 0 <= p_value <= 1


@given(samples, st.integers(3, 20))
@settings(max_examples=100)
def test_bins_keep_every_value(values, bins):
    edges = metrics.reference_bins(values, bins)
    assert metrics.bin_counts(values, edges).sum() == len(values)
    assert np.all(np.diff(edges) > 0)
