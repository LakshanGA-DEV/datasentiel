"""Labels that the rest of the data speaks against."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
import pytest

from datasentinel_engine.gate import GatePolicy
from datasentinel_engine.labels import _swap, check_labels
from datasentinel_engine.pipeline import AnalysisConfig, run_analysis

KINDS = np.array(["ant", "bee", "cat"])


@pytest.fixture
def rng():
    return np.random.default_rng(7)


@pytest.fixture
def clear(rng):
    """Three groups that two columns tell apart, and one column of noise."""
    kind = rng.integers(0, 3, 600)
    return pd.DataFrame(
        {
            "length": kind * 4 + rng.normal(size=600),
            "weight": (kind == 1) * 5 + rng.normal(size=600),
            "noise": rng.normal(size=600),
            "kind": KINDS[kind],
        }
    )


def damage(data: pd.DataFrame, rows: list[int], column: str = "kind") -> pd.DataFrame:
    """Give the rows the next label in the alphabet."""
    changed = data.copy()
    following = dict(zip(KINDS, np.roll(KINDS, -1), strict=True))
    changed.loc[rows, column] = [following[v] for v in data.loc[rows, column]]
    return changed


def test_finds_changed_labels_and_says_what_they_should_be(make, clear):
    rows = list(range(0, 600, 25))
    result = check_labels(make(damage(clear, rows)).table, "kind")
    assert result.status == "checked"
    assert result.reliability == "reliable"
    named = {x.row - 1: x for x in result.listed}
    right = [r for r in rows if r in named]
    assert len(right) >= 0.8 * len(rows)
    assert len(right) >= 0.8 * len(named)
    assert all(named[r].suggested == clear.kind[r] and named[r].given != clear.kind[r] for r in right)
    chances = [x.probability for x in result.listed]
    assert chances == sorted(chances, reverse=True)
    assert min(chances) >= 0.5


def test_clean_labels_raise_almost_nothing(make, clear):
    result = check_labels(make(clear).table, "kind")
    assert result.reliability == "reliable"
    assert result.share <= 0.01


def test_names_nobody_when_the_columns_know_nothing(make, rng):
    data = pd.DataFrame({"a": rng.normal(size=500), "b": rng.normal(size=500), "y": KINDS[rng.integers(0, 3, 500)]})
    result = check_labels(make(data).table, "y")
    assert result.status == "checked"
    assert result.reliability == "none"
    assert result.suspects == 0
    assert result.listed == []
    assert "names nobody" in result.reason


def test_same_data_same_answer(make, clear):
    dataset = make(damage(clear, [3, 40, 77])).table
    assert check_labels(dataset, "kind") == check_labels(dataset, "kind")


def test_works_on_text(make, rng):
    words = {"sport": "match goal team score win coach", "food": "bread salt oven taste cook soup"}
    label = rng.choice(list(words), 300)
    texts = [" ".join(rng.choice(words[v].split(), 5)) + f" {i}" for i, v in enumerate(label)]
    data = pd.DataFrame({"text": texts, "topic": label})
    wrong = [5, 60, 120, 180, 240]
    data.loc[wrong, "topic"] = ["food" if v == "sport" else "sport" for v in data.loc[wrong, "topic"]]
    result = check_labels(make(data).table, "topic")
    assert {x.row - 1 for x in result.listed} >= set(wrong)


@pytest.mark.parametrize(
    ("labels", "why"),
    [
        (["same"] * 200, "Fewer than two labels"),
        ([f"id{i}" for i in range(200)], "Fewer than two labels"),
        ([None] * 150 + ["a", "b"] * 25, "Only 50 rows"),
    ],
)
def test_says_why_it_cannot_check(make, rng, labels, why):
    result = check_labels(make(pd.DataFrame({"x": rng.normal(size=200), "y": labels})).table, "y")
    assert result.status == "not_checked"
    assert why in result.reason


def test_a_measurement_is_not_a_label(make, rng):
    y = np.repeat(rng.normal(size=30), 20)
    result = check_labels(make(pd.DataFrame({"x": rng.normal(size=600), "y": y})).table, "y")
    assert result.status == "not_checked"
    assert "measurement" in result.reason


def test_nothing_to_learn_from(make):
    result = check_labels(make(pd.DataFrame({"x": ["same"] * 200, "y": ["a", "b"] * 100})).table, "y")
    assert result.status == "not_checked"
    assert "No other column" in result.reason


def test_rows_without_a_label_are_counted_not_guessed(make, clear):
    clear.loc[[0, 1, 2], "kind"] = None
    result = check_labels(make(clear).table, "kind")
    assert (result.checked, result.skipped) == (597, 3)
    assert not {1, 2, 3} & {x.row for x in result.listed}


def test_swapping_keeps_every_label_as_common_as_it_was(rng):
    labels = rng.choice(3, 1000, p=[0.7, 0.25, 0.05])
    changed, hit = _swap(labels, 50, rng)
    assert hit.sum() == 50
    assert (changed[hit] != labels[hit]).all()
    assert (changed[~hit] == labels[~hit]).all()
    assert (np.bincount(changed) == np.bincount(labels)).all()


def test_swapping_stops_when_one_label_is_left(rng):
    changed, hit = _swap(np.array([0] * 99 + [1]), 50, rng)
    assert hit.sum() <= 2
    assert changed.sum() == 1


# ------------------------------------------------------------------ the gate


def analyse(dataset, **options: Any):
    return run_analysis(dataset, as_of=datetime(2026, 12, 1, tzinfo=UTC), **options)


def finding(result, action):
    return [f for f in getattr(result.decision, action) if f.check.startswith("labels")]


def test_only_runs_when_asked(make, clear):
    result = analyse(make(clear), config=AnalysisConfig(target_column="kind"))
    assert result.labels is None
    assert not any(f.check.startswith("labels") for f in result.decision.passed)


def test_the_policy_decides_what_wrong_labels_mean(make, clear):
    dataset = make(damage(clear, list(range(0, 600, 25))))
    config = AnalysisConfig(target_column="kind", check_labels=True)
    warned = analyse(dataset, config=config)
    assert finding(warned, "warnings")
    assert warned.decision.status != "BLOCK"
    assert any(e.source == "labels.listed" for e in warned.explanations)
    blocked = analyse(dataset, config=config, policy=GatePolicy(suspect_labels="block"))
    assert blocked.decision.status == "BLOCK"
    assert "probably wrong" in finding(blocked, "blocking")[0].message
    allowed = GatePolicy(suspect_labels="block", max_suspect_label_fraction=0.2)
    assert analyse(dataset, config=config, policy=allowed).decision.status != "BLOCK"


def test_an_answer_that_cannot_be_trusted_never_decides(make, rng):
    data = pd.DataFrame({"a": rng.normal(size=500), "y": KINDS[rng.integers(0, 3, 500)]})
    config = AnalysisConfig(target_column="y", check_labels=True)
    decision = analyse(make(data), config=config, policy=GatePolicy(suspect_labels="block")).decision
    assert not [f for f in decision.blocking + decision.warnings if f.check.startswith("labels")]
