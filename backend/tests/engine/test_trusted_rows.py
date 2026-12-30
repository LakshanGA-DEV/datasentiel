"""The rule that compares every row with a trusted version."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from datasentinel_engine.contracts import Contract, evaluate_contract, rows_breaking
from datasentinel_engine.gate import GateStatus
from datasentinel_engine.pipeline import run_analysis

NOW = datetime(2026, 1, 2, tzinfo=UTC)


def contract(**changes):
    rule = {"id": "r", "type": "matches_reference", "key": ["day"], "columns": ["label"], "severity": "critical"}
    return Contract.model_validate({"rules": [{**rule, **changes}]})


def frame(n=60):
    return pd.DataFrame(
        {
            "day": [f"d{i}" for i in range(n)],
            "x": np.arange(n) / 4,
            "label": np.where(np.arange(n) % 3 == 0, "rain", "sun"),
        }
    )


def check(make, now, before, **changes):
    c = contract(**changes)
    now, before = make(now).table, make(before).table
    result = evaluate_contract(now, c, NOW, before).result.results[0]
    return result, rows_breaking(now, c.rules[0], NOW, before).tolist()


def test_an_unchanged_copy_passes_in_any_order(make):
    result, rows = check(make, frame().sample(frac=1, random_state=1), frame())
    assert (result.status, result.violations, rows) == ("pass", 0, [])


def test_one_plausible_swapped_label_is_found_and_named(make):
    now = frame()
    now.loc[41, "label"] = "rain"
    result, rows = check(make, now, frame())
    assert result.status == "fail"
    assert rows == [42]
    assert result.evidence == [{"row": 42, "column": "label", "trusted": "sun", "now": "rain"}]


def test_reports_stop_at_five_rows_but_every_row_can_be_listed(make):
    now = frame()
    now.loc[:19, "label"] = "fog"
    result, rows = check(make, now, frame())
    assert len(result.evidence) == 5
    assert rows == list(range(1, 21))


def test_a_label_that_went_missing_counts_as_changed(make):
    now = frame()
    now.loc[7, "label"] = None
    result, rows = check(make, now, frame())
    assert rows == [8]
    assert result.evidence[0]["now"] is None


def test_new_and_missing_rows(make):
    before, now = frame(60).iloc[:50], frame(60).iloc[10:]
    result, rows = check(make, now, before)
    assert (result.status, rows) == ("pass", [])
    assert "10 rows are new; 10 trusted rows are missing" in result.actual
    assert check(make, now, before, allow_missing_rows=False)[0].status == "fail"
    assert check(make, now, before, allow_new_rows=False)[1] == list(range(41, 51))


def test_nothing_found_again_is_not_agreement(make):
    now = frame()
    now["day"] = "other" + now["day"]
    assert check(make, now, frame())[0].status == "fail"


def test_tolerance(make):
    now = frame()
    now.loc[[0, 1, 2], "label"] = "fog"
    assert check(make, now, frame(), tolerance=0.05)[0].status == "pass"
    assert check(make, now, frame(), tolerance=0.04)[0].status == "fail"


def test_the_same_values_written_differently_are_equal(make):
    before = "day,label\n" + "\n".join(f"2026/01/{i:02d},{i}" for i in range(1, 29))
    now = "day,label\n" + "\n".join(f"2026-01-{i:02d},{i}.0" for i in range(1, 29))
    assert check(make, now, before)[0].status == "pass"


def test_a_word_among_numbers_does_not_hide_or_invent_changes(make):
    before = "day,label\n" + "\n".join(f"a{i},{i}.50" for i in range(1, 40))
    lines = [f"a{i},{i}.5" for i in range(1, 40)]
    lines[4] = "a5,unknown"
    lines[9] = "a10,99.5"
    assert check(make, "day,label\n" + "\n".join(lines), before)[1] == [5, 10]


def test_repeated_and_empty_keys(make):
    before = pd.DataFrame({"day": ["a", "a", "b", None], "label": ["x", "y", "z", "w"]})
    now = pd.DataFrame({"day": ["a", "b", None, "b"], "label": ["x", "z", "w", "q"]})
    result, rows = check(make, now, before)
    assert rows == [4]  # the second b; the row without a key counts as new
    assert "1 rows are new" in result.actual


def test_without_a_reference_the_rule_fails(make):
    result = evaluate_contract(make(frame()).table, contract(), NOW).result.results[0]
    assert result.status == "fail"
    assert "No reference version" in result.actual


@pytest.mark.parametrize("where", ["now", "before"])
def test_a_missing_column_fails(make, where):
    now, before = frame(), frame()
    if where == "now":
        now = now.drop(columns="label")
    else:
        before = before.drop(columns="label")
    result, rows = check(make, now, before)
    assert (result.status, rows) == ("fail", [])


def test_a_column_is_either_key_or_compared():
    with pytest.raises(ValidationError, match="both a key"):
        contract(columns=["day"])


def test_the_gate_blocks_one_swapped_label_that_every_other_check_accepts(make):
    before, now = frame(400), frame(400)
    now.loc[100, "label"] = "rain" if now.loc[100, "label"] == "sun" else "sun"
    reference = make(before)
    loose = Contract.model_validate(
        {"rules": [{"id": "known", "type": "allowed_values", "column": "label", "values": ["sun", "rain"]}]}
    )
    assert run_analysis(make(now), as_of=NOW, contract=loose, reference=reference).decision.status != GateStatus.BLOCK
    strict = run_analysis(make(now), as_of=NOW, contract=contract(), reference=reference).decision
    assert strict.status == GateStatus.BLOCK
    assert [f.check for f in strict.blocking] == ["contract.r"]


def test_the_trusted_version_matches_itself(make):
    same = make(frame(200))
    result = run_analysis(same, as_of=NOW, contract=contract(), trusted=same)
    assert result.decision.status != GateStatus.BLOCK
    assert result.drift is None


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(flips=st.sets(st.integers(0, 59), max_size=20), seed=st.integers(0, 1000))
def test_exactly_the_changed_rows_are_listed(make, flips, seed):
    now = frame().sample(frac=1, random_state=seed).reset_index(drop=True)
    for i in flips:
        now.loc[i, "label"] = "sun" if now.loc[i, "label"] == "rain" else "rain"
    assert check(make, now, frame())[1] == sorted(i + 1 for i in flips)
