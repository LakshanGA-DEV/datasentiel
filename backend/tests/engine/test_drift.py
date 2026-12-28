from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from benchmarks.generator import make_clean
from pydantic import ValidationError

from datasentinel_engine.drift import DriftConfig, compare_tables

NONE, POTENTIAL, SIGNIFICANT, INSUFFICIENT = (
    "no_significant_drift", "potential_drift", "significant_drift", "insufficient_evidence",
)  # fmt: skip


@pytest.fixture
def rng():
    return np.random.default_rng(42)


@pytest.fixture
def compare(make):
    def run(a: dict, b: dict, target: str | None = None, **config):
        # A second column keeps rows with a missing value from being blank lines.
        a, b = pd.DataFrame(a).assign(pad="x"), pd.DataFrame(b).assign(pad="x")
        return compare_tables(make(a).table, make(b).table, DriftConfig(**config), target)

    return run


def feature(result, name="x"):
    return next(f for f in result.features if f.feature == name)


def test_same_data_has_no_drift(compare, rng):
    values = {"x": rng.normal(size=2000), "c": rng.choice(list("abc"), 2000)}
    result = compare(values, values)
    assert result.classification == NONE
    assert feature(result).psi == 0
    assert feature(result).tests[0].p_value == 1


def test_clear_shift(compare, rng):
    result = compare({"x": rng.normal(size=2000)}, {"x": rng.normal(1, size=1500)})
    f = feature(result)
    assert f.classification == SIGNIFICANT
    assert f.wasserstein_normalized == pytest.approx(1, abs=0.1)
    assert 0.9 < f.summary["mean_difference_low"] < f.summary["mean_difference_high"] < 1.2
    assert f.tests[0].q_value < 1e-6
    assert (f.reference_size, f.current_size) == (2000, 1500)


def test_detectable_but_tiny_change_is_not_an_alert(compare, rng):
    """Statistical significance alone must not raise an alarm."""
    result = compare({"x": rng.normal(size=200_000)}, {"x": rng.normal(0.02, size=200_000)})
    f = feature(result)
    assert f.tests[0].q_value < 0.05
    assert f.classification == NONE
    assert "below every configured threshold" in " ".join(f.reasons)


def test_small_samples_are_insufficient_evidence(compare, rng):
    result = compare({"x": rng.normal(size=30)}, {"x": rng.normal(3, size=2000)})
    assert feature(result).classification == INSUFFICIENT
    assert "30 reference" in feature(result).reasons[0]
    assert feature(result, "pad").classification == INSUFFICIENT
    assert result.classification == INSUFFICIENT


def test_noise_in_modest_samples_is_not_drift(compare):
    alarms = 0
    for seed in range(60):
        rng = np.random.default_rng(seed)
        result = compare({"x": rng.normal(size=60)}, {"x": rng.normal(size=60)})
        alarms += feature(result).classification == SIGNIFICANT
    assert alarms <= 3


@pytest.mark.parametrize(("before", "after", "expected"), [(5, 5, NONE), (5, 6, SIGNIFICANT)])
def test_constant_columns(compare, before, after, expected):
    assert feature(compare({"x": [before] * 300}, {"x": [after] * 300})).classification == expected


def test_constant_that_starts_to_vary(compare, rng):
    f = feature(compare({"x": [5.0] * 300}, {"x": rng.normal(5, 1, 300)}))
    assert f.classification == SIGNIFICANT
    assert np.isfinite(f.psi)


def test_unequal_sizes(compare, rng):
    assert feature(compare({"x": rng.normal(size=20_000)}, {"x": rng.normal(size=200)})).classification == NONE
    assert (
        feature(compare({"x": rng.normal(size=20_000)}, {"x": rng.normal(1, size=200)})).classification == SIGNIFICANT
    )


def test_missing_heavy_column(compare, rng):
    before, after = rng.normal(size=1000), rng.normal(size=1000)
    after[rng.random(1000) < 0.6] = np.nan
    result = compare({"x": before}, {"x": after})
    f = feature(result)
    # The values that remain follow the same distribution; only presence changed.
    assert f.classification == NONE
    assert f.missingness.classification == SIGNIFICANT
    assert f.missingness.difference_low < 0.6 < f.missingness.difference_high
    assert result.missingness_drift == ["x"]


def test_all_missing_column(compare, rng):
    """An emptied column is a missingness problem, not a change of type."""
    result = compare({"x": rng.normal(size=500)}, {"x": [None] * 500})
    assert result.not_compared[0].column == "x"
    assert result.not_compared[0].missingness.classification == SIGNIFICANT
    assert result.missingness_drift == ["x"]
    assert result.schema_changes == []


def test_one_rare_category_is_pooled(compare):
    before, after = ["a"] * 500 + ["b"] * 498 + ["c"], ["a"] * 200 + ["b"] * 798 + ["c"]
    f = feature(compare({"x": before}, {"x": after}))
    assert f.tests[0].applicable
    assert f.classification == SIGNIFICANT


def test_unseen_and_vanished_categories(compare, rng):
    result = compare(
        {"x": rng.choice(["a", "b", "old"], 1000, p=[0.5, 0.45, 0.05])},
        {"x": rng.choice(["a", "b", "new"], 1000, p=[0.5, 0.47, 0.03])},
    )
    f = feature(result)
    assert f.unseen_categories == ["new"]
    assert f.vanished_categories == ["old"]
    assert f.classification in (POTENTIAL, SIGNIFICANT)


def test_categorical_shift(compare, rng):
    f = feature(compare({"x": rng.choice(list("ab"), 2000)}, {"x": rng.choice(list("ab"), 2000, p=[0.2, 0.8])}))
    assert f.classification == SIGNIFICANT
    assert f.tests[0].name.startswith("Chi-square")


def test_rare_categories_do_not_break_the_test(compare, rng):
    many = [f"v{i}" for i in range(400)]
    weights = 1 / np.arange(1, 401)
    weights /= weights.sum()
    result = compare({"x": rng.choice(many, 3000, p=weights)}, {"x": rng.choice(many, 3000, p=weights)})
    f = feature(result)
    assert f.tests[0].applicable
    assert f.classification == NONE


def test_discrete_numbers_use_chi_square(compare, rng):
    f = feature(compare({"x": rng.poisson(1, 1000)}, {"x": rng.poisson(2, 1000)}))
    assert f.treated_as_discrete
    assert f.classification == SIGNIFICANT


def test_label_shift_is_kept_apart_from_features(compare, rng):
    noise = rng.normal(size=2000)
    result = compare({"x": noise, "y": rng.random(2000) < 0.3}, {"x": noise, "y": rng.random(2000) < 0.05}, target="y")
    assert result.label_shift == SIGNIFICANT
    assert result.significant_features == []
    assert result.classification == NONE
    assert feature(result, "y").role == "label"


def test_schema_mismatch(compare, rng):
    values = rng.normal(size=200)
    result = compare({"x": values, "gone": values}, {"x": [f"v{int(v)}" for v in values], "new": values})
    kinds = {(c.kind, c.column) for c in result.schema_changes}
    assert kinds == {("removed", "gone"), ("added", "new"), ("type_changed", "x")}
    assert "type changed" in result.not_compared[0].reason


def test_identifiers_and_dates_are_not_compared(compare):
    days = pd.date_range("2024-01-01", periods=800).astype(str)
    repeated = [*range(5000, 5760), *range(5000, 5040)]
    result = compare(
        {"id": range(800), "ref": [f"a{i}" for i in range(800)], "day": days},
        {"id": repeated, "ref": [f"b{i}" for i in range(800)], "day": days[::-1]},
    )
    assert {n.column for n in result.not_compared} == {"id", "ref", "day"}


def test_multiple_testing_correction_controls_false_alarms(compare, rng):
    """With 30 unchanged features, some raw p-value is below 0.05 in most runs.

    After correction that should happen in about 5% of the runs.
    """
    names = [f"f{i}" for i in range(30)]
    raw = corrected = 0
    for _ in range(20):
        result = compare({n: rng.normal(size=400) for n in names}, {n: rng.normal(size=400) for n in names})
        tests = [f.tests[0] for f in result.features if f.feature != "pad"]
        assert all(t.q_value >= t.p_value for t in tests)
        raw += any(t.p_value <= 0.05 for t in tests)
        corrected += any(t.q_value <= 0.05 for t in tests)
    assert raw >= 10
    assert corrected <= 3


def test_a_large_difference_that_chance_explains_is_not_drift(compare):
    """Small samples differ a lot by chance, so the size of a change is not enough."""
    looked_large = 0
    for seed in range(40):
        rng = np.random.default_rng(seed)
        f = feature(compare({"x": rng.normal(size=60)}, {"x": rng.normal(size=60)}))
        if f.tests[0].q_value > 0.05:
            assert f.classification == NONE
            if f.wasserstein_normalized >= 0.25:
                looked_large += 1
                assert "by chance" in " ".join(f.reasons)
    assert looked_large >= 3


def test_small_clean_datasets_rarely_alarm(make):
    alarms = 0
    for seed in range(40):
        a, b = (make_clean(100, np.random.default_rng([seed, side]), 1 + side * 5_000) for side in (0, 1))
        result = compare_tables(make(a).table, make(b).table, target_column="churned")
        assert "customer_id" in {n.column for n in result.not_compared}
        alarms += result.classification in (POTENTIAL, SIGNIFICANT)
    # Two families at a 5% error rate give 4 on average; more than 9 has a chance below 1%.
    assert alarms <= 9


def test_thresholds_are_configurable(compare, rng):
    a, b = {"x": rng.normal(size=5000)}, {"x": rng.normal(0.15, size=5000)}
    assert feature(compare(a, b)).classification == POTENTIAL
    strict = {"wasserstein_potential": 0.05, "wasserstein_significant": 0.1}
    assert feature(compare(a, b, **strict)).classification == SIGNIFICANT
    loose = {"wasserstein_potential": 1, "wasserstein_significant": 2}
    assert feature(compare(a, b, **loose)).classification == NONE
    with pytest.raises(ValidationError):
        DriftConfig(psi_potential=0.5, psi_significant=0.1)


def test_result_is_order_independent(make, rng):
    frame = pd.DataFrame({"x": rng.normal(size=500), "c": rng.choice(list("abc"), 500)})
    other = pd.DataFrame({"x": rng.normal(0.4, size=500), "c": rng.choice(list("abc"), 500)})
    first = compare_tables(make(frame).table, make(other).table)
    second = compare_tables(make(frame.sample(frac=1, random_state=1)).table, make(other).table)
    assert feature(first).psi == pytest.approx(feature(second).psi)
    assert feature(first).tests[0].p_value == pytest.approx(feature(second).tests[0].p_value)


def test_histogram_shares_sum_to_one(compare, rng):
    d = feature(compare({"x": rng.lognormal(size=900)}, {"x": rng.lognormal(0.5, size=700)})).distribution
    assert sum(d.reference) == pytest.approx(1)
    assert sum(d.current) == pytest.approx(1)


def test_extreme_values_do_not_flatten_the_chart(compare, rng):
    values = rng.normal(50, 5, 2000)
    spoiled = values.copy()
    spoiled[:80] = rng.uniform(50_000, 99_999, 80)
    d = feature(compare({"x": values}, {"x": spoiled})).distribution
    assert d.clipped
    assert d.edges[-1] < 100
    assert sum(d.current) == pytest.approx(1)
    assert d.current[-1] >= 0.04


def test_placeholders_are_left_out_of_the_chart(compare, rng):
    values = rng.normal(50, 5, 2000)
    spoiled = values.copy()
    spoiled[:80] = 99_999
    f = feature(compare({"x": values}, {"x": spoiled}))
    assert f.distribution.edges[-1] < 100
    assert sum(f.distribution.current) == pytest.approx(1)
    assert f.missingness.current_placeholders == 80
