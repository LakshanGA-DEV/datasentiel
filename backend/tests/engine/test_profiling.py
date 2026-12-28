from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from datasentinel_engine.profiling import excess_kurtosis, profile_table, skewness


def column(profile, name):
    return next(c for c in profile.columns if c.name == name)


def test_numeric_statistics_match_pandas(make):
    rng = np.random.default_rng(3)
    values = pd.Series(rng.gamma(2, 3, 5000))
    values[rng.random(5000) < 0.1] = np.nan
    stats = column(profile_table(make(pd.DataFrame({"x": values, "k": 1})).table), "x")
    n = stats.numeric
    assert stats.missing_count == values.isna().sum()
    assert n.mean == pytest.approx(values.mean())
    assert n.std == pytest.approx(values.std())
    assert n.median == pytest.approx(values.median())
    assert n.quantiles["p95"] == pytest.approx(values.quantile(0.95))
    assert n.iqr == pytest.approx(values.quantile(0.75) - values.quantile(0.25))
    assert n.skewness == pytest.approx(values.skew())
    assert n.excess_kurtosis == pytest.approx(values.kurt())
    assert stats.unique_count == values.nunique()
    q1, q3 = values.quantile([0.25, 0.75])
    outside = (values < q1 - 1.5 * (q3 - q1)) | (values > q3 + 1.5 * (q3 - q1))
    assert n.outlier_count == outside.sum()
    assert n.shape == "right-skewed"
    assert sum(b.count for b in n.histogram) + n.histogram_above + n.histogram_below == values.notna().sum()


def test_moments_of_constants_are_undefined():
    # 0.1 is not exact in binary; rounding must not turn into a fake skewness.
    assert skewness(np.full(50, 0.1)) is None
    assert excess_kurtosis(np.full(50, 0.1)) is None
    assert skewness(np.array([1.0, 2.0])) is None


def test_categories(make):
    d = make("c\n" + "Red\n" * 60 + "blue\n" * 38 + "red \n" * 2 + "NA\n")
    c = column(profile_table(d.table), "c")
    assert c.unique_count == 3
    assert c.missing_count == 1
    assert c.categorical.top_values[0].value == "Red"
    assert c.categorical.top_values[0].fraction == pytest.approx(0.6)
    assert c.categorical.inconsistent_count == 2
    assert c.categorical.inconsistent_examples == [["Red", "red "]]


def test_dataset_level_facts(make):
    frame = pd.DataFrame(
        {
            "user_id": range(100),
            "constant": "x",
            "empty": [None] * 100,
            "label": ["no"] * 96 + ["yes"] * 4,
            "score": np.random.default_rng(0).random(100),
        }
    )
    frame = pd.concat([frame, frame.head(5)])
    p = profile_table(make(frame).table, target_column="label")
    assert p.duplicate_rows == 5
    assert p.constant_columns == ["constant"]
    assert p.potential_identifiers == ["user_id"]  # An identifier with repeats is still one, and says so.
    assert "5 rows repeat" in next(o.message for o in p.observations if o.code == "repeated_identifier")
    assert p.class_distribution[0].value == "no"
    assert p.class_imbalance_ratio == pytest.approx(101 / 4)
    found = {o.code for o in p.observations}
    assert {"duplicate_rows", "constant_column", "empty_column", "class_imbalance"} <= found


def test_identifier_detection_is_careful(make):
    rng = np.random.default_rng(1)
    frame = pd.DataFrame(
        {
            "id": range(300),
            "ref": [f"u{i}" for i in range(300)],
            "income": rng.permutation(10**6)[:300],
            "z": rng.random(300),
        }
    )
    assert profile_table(make(frame).table).potential_identifiers == ["id", "ref"]


def test_infinite_values_do_not_poison_statistics(make):
    c = column(profile_table(make("x,k\n1,1\n2,1\ninf,1\n3,1\n").table), "x")
    assert c.numeric.infinite == 1
    assert c.numeric.mean == pytest.approx(2)


def test_large_offset_histogram(make):
    p = profile_table(make(pd.DataFrame({"x": [5.0] * 50, "y": range(50)})).table)
    assert column(p, "x").numeric.histogram[0].count == 50
    assert column(p, "x").numeric.shape == "constant"
