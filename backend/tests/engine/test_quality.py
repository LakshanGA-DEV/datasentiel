"""Anomalies, scoring, the gate, explanations, reports and determinism."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from benchmarks.generator import FAULTS, TARGET, make_clean, make_sample
from pydantic import ValidationError

from datasentinel_engine.anomaly import AnomalyConfig, detect_anomalies
from datasentinel_engine.contracts import Contract, suggest_contract
from datasentinel_engine.gate import GatePolicy
from datasentinel_engine.pipeline import AnalysisConfig, run_analysis
from datasentinel_engine.profiling import profile_table
from datasentinel_engine.report import ReportContext, to_html, to_markdown

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def analyse(make):
    clean = make(make_clean(3000, np.random.default_rng(5)))
    contract = suggest_contract(profile_table(clean.table))

    def run(frame, *, policy=None, use_contract=True, use_reference=True, config=None):
        return run_analysis(
            make(frame),
            as_of=NOW,
            contract=contract if use_contract else None,
            reference=clean if use_reference else None,
            policy=policy,
            config=config or AnalysisConfig(target_column=TARGET),
        )

    return run


# ---- anomalies


def test_planted_outliers_are_found(make):
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({"a": rng.normal(size=2000), "b": rng.normal(size=2000)})
    frame.loc[[10, 500], "a"] = [40, -35]
    result = detect_anomalies(make(frame).table)
    assert {r.row for r in result.records[:2]} == {11, 501}
    assert set(result.records[0].methods) >= {"robust_z", "iqr"}
    assert result.records[0].features == ["a"]


def test_well_behaved_data_raises_few_anomalies(make):
    rng = np.random.default_rng(1)
    frame = pd.DataFrame({c: rng.normal(size=5000) for c in "abc"})
    result = detect_anomalies(make(frame).table)
    assert result.anomalous_fraction < 0.01


def test_z_score_is_skipped_when_not_normal(make):
    frame = pd.DataFrame({"a": np.random.default_rng(2).standard_t(1.5, 1000), "k": 1})
    result = detect_anomalies(make(frame).table, AnomalyConfig(methods=["z_score"]))
    assert "not close to normal" in result.skipped[0].reason
    assert result.anomalous_rows == 0


def test_spiky_columns_are_skipped_not_flagged(make):
    frame = pd.DataFrame({"a": [0] * 900 + list(range(100)), "k": 1})
    result = detect_anomalies(make(frame).table, AnomalyConfig(methods=["robust_z", "iqr"]))
    assert result.anomalous_rows == 0
    assert {s.feature for s in result.skipped} == {"a", "k"}


def test_record_list_is_capped_but_counts_are_not(make):
    rng = np.random.default_rng(3)
    values = rng.normal(size=3000)
    values[:120] = 1000
    result = detect_anomalies(
        make(pd.DataFrame({"a": values, "k": 1})).table, AnomalyConfig(methods=["robust_z"], max_records=20)
    )
    assert result.anomalous_rows >= 120
    assert result.records_shown == len(result.records) == 20


def test_overlap_with_contract(analyse):
    result = analyse(make_sample("invalid_values", 3000, 1).frame)
    o = result.anomalies.overlap
    assert o.both > 0
    assert o.anomalous_only + o.both == result.anomalies.anomalous_rows


# ---- scoring


def dimension(result, name):
    return next(d for d in result.scores.dimensions if d.name == name)


def test_score_is_the_documented_sum(analyse):
    s = analyse(make_sample("multiple", 3000, 3).frame).scores
    assert s.overall == pytest.approx(sum(d.score * d.weight for d in s.dimensions), abs=0.01)
    assert s.coverage == 1
    assert sum(d.effective_weight for d in s.dimensions) == pytest.approx(1)


def test_missing_evidence_is_not_a_perfect_score(analyse):
    result = analyse(make_sample("clean", 2000, 1).frame, use_contract=False, use_reference=False)
    assert dimension(result, "statistical_stability").score is None
    assert dimension(result, "schema_compliance").score is None
    assert result.scores.coverage == pytest.approx(0.65)
    assert result.decision.status == "WARNING"


def test_completeness_by_hand(make):
    r = run_analysis(make("a,b\n1,\n2,x\n3,\n4,y\n"), as_of=NOW)
    assert dimension(r, "completeness").score == pytest.approx(75)


def test_critical_violation_shows_despite_a_high_score(analyse):
    frame = make_sample("clean", 3000, 2).frame
    frame.loc[0, "customer_id"] = frame.loc[1, "customer_id"]
    result = analyse(frame)
    assert result.scores.overall > 99
    assert result.scores.warning.startswith("1 critical")
    assert result.decision.status == "BLOCK"


# ---- gate


def test_clean_data_passes(analyse):
    for seed in range(5):
        result = analyse(make_sample("clean", 3000, seed).frame)
        assert result.decision.status == "PASS", [f.message for f in result.decision.warnings]


@pytest.mark.parametrize("kind", [*FAULTS, "multiple"])
@pytest.mark.parametrize("seed", range(3))
def test_faulty_data_never_passes(analyse, kind, seed):
    sample = make_sample(kind, 3000, seed)
    result = analyse(sample.frame)
    assert result.decision.status != "PASS", sample.faults


def test_policy_decides_whether_drift_blocks(analyse):
    frame = make_sample("clean", 3000, 1).frame
    frame["income"] *= 2
    assert analyse(frame).decision.status == "WARNING"
    assert analyse(frame, policy=GatePolicy(significant_drift="block")).decision.status == "BLOCK"
    lenient = GatePolicy(significant_drift="ignore", severity_actions={"medium": "ignore"})
    decision = analyse(frame, policy=lenient).decision
    assert decision.status == "PASS"
    # Ignored findings stay in the record.
    assert any("income" in f.message for f in decision.ignored)


def test_dimension_minimum_blocks(analyse):
    frame = make_sample("clean", 3000, 1).frame
    frame.loc[:299, "income"] = np.nan
    policy = GatePolicy(dimension_minimums={"completeness": 99.9})
    assert "completeness" in analyse(frame, policy=policy).decision.blocking[0].message


def test_share_of_drifted_features_can_block(analyse):
    frame = make_sample("clean", 3000, 1).frame
    frame[["income", "age", "usage_gb"]] *= 3
    assert analyse(frame, policy=GatePolicy(max_significant_share=0.2)).decision.status == "BLOCK"


def test_decision_is_reproducible(analyse):
    frame = make_sample("multiple", 3000, 8).frame
    first, second = analyse(frame), analyse(frame)
    assert first.decision.decision_hash == second.decision.decision_hash
    assert first.model_dump_json() == second.model_dump_json()
    changed = analyse(frame, policy=GatePolicy(min_score_warn=84))
    assert changed.decision.decision_hash != first.decision.decision_hash


def test_bad_policies_are_refused():
    for bad in (
        {"min_score_block": 90, "min_score_warn": 80},
        {"dimension_minimums": {"nope": 5}},
        {"dimension_minimums": {"validity": 500}},
        {"significant_drift": "explode"},
        {"weights": dict.fromkeys(["completeness", "validity", "uniqueness", "consistency", "schema_compliance", "statistical_stability"], 0)},
    ):  # fmt: skip
        with pytest.raises(ValidationError):
            GatePolicy.model_validate(bad)


# ---- explanations and reports


def test_explanations_only_use_measured_numbers(analyse):
    """Every number in an explanation must appear in the result it cites."""
    frame = make_sample("clean", 3000, 1).frame
    frame["income"] *= 1.6
    result = analyse(frame)
    item = next(e for e in result.explanations if e.source == "drift.features.income")
    f = next(f for f in result.drift.features if f.feature == "income")
    assert "significant distribution change" in item.headline
    known = [v for v in f.summary.values() if v is not None]
    known += [f.psi, f.psi_noise_floor, f.wasserstein_normalized, f.tests[0].q_value, 0.1, 0.25, 0.0001, 0.95]
    for text in re.findall(r"\d[\d,]*\.?\d*%?", " ".join(item.observed)):
        value = float(text.strip(",").rstrip("%.").replace(",", "")) / (100 if text.endswith("%") else 1)
        assert any(value == pytest.approx(k, rel=5e-3, abs=6e-4) for k in known), text
    assert item.possible_causes
    assert "because" not in " ".join(item.observed)


def test_reports_render_and_escape(make):
    d = make('"<script>alert(1)</script>|x",b\n1,2\n1,2\n')
    contract = Contract.model_validate(
        {"rules": [{"id": "u", "type": "unique", "column": "<script>alert(1)</script>|x", "severity": "critical"}]}
    )
    result = run_analysis(d, as_of=NOW, contract=contract)
    context = ReportContext(
        analysis_id="a1", dataset="<b>evil</b>", version=1, content_hash="c", schema_fingerprint="s", reference=None,
        contract="k v1", policy="p v1", engine_version="1", analysed_at=NOW.isoformat(),
    )  # fmt: skip
    page, text = to_html(result, context), to_markdown(result, context)
    assert "<script>" not in page
    assert "<b>evil" not in page
    assert "<script>" not in text
    assert "BLOCK" in page
    assert result.decision.decision_hash in text
    assert result.decision.decision_hash in page


def test_result_is_strict_json(analyse):
    frame = make_sample("multiple", 500, 2).frame
    frame["income"] = np.inf
    payload = analyse(frame).model_dump_json()
    json.loads(payload, parse_constant=lambda name: pytest.fail(f"{name} is not JSON"))


def test_the_summary_says_what_to_do_first(analyse):
    rng = np.random.default_rng(8)
    good = analyse(make_clean(1500, rng)).summary
    assert good[0].startswith("You can use this version. Every release condition")
    bad = make_clean(1500, rng)
    bad.loc[:200, "customer_id"] = bad.customer_id[0]
    bad["monthly_charges"] = rng.permutation(bad["monthly_charges"])
    lines = analyse(bad).summary
    assert lines[0] == "Do not train on this version or release it yet."
    assert any("customer_id" in line for line in lines[1:4])
    assert any(line.startswith("Start here: ") for line in lines)
    assert len(lines) <= 7
