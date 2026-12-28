"""Problems that no single-column statistic shows: placeholders, broken relations, leaked labels."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from benchmarks.generator import make_clean
from scipy import stats

from datasentinel_engine.anomaly import AnomalyConfig, _choose_scale, detect_anomalies
from datasentinel_engine.contracts import Contract, evaluate_contract, suggest_contract
from datasentinel_engine.drift import DriftConfig, compare_tables, metrics
from datasentinel_engine.gate import GatePolicy
from datasentinel_engine.ingestion.inference import _luhn
from datasentinel_engine.pipeline import AnalysisConfig, run_analysis
from datasentinel_engine.placeholders import find_placeholders
from datasentinel_engine.profiling import _one_edit_apart, find_typos, profile_table
from datasentinel_engine.relationships import measure_relationships
from datasentinel_engine.report import ReportContext, to_html, to_markdown

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture
def rng():
    return np.random.default_rng(11)


def found(make, values, certain=True):
    frame = pd.DataFrame({"x": values, "pad": 1})
    return {p.value: p.count for p in find_placeholders(make(frame).table.load("x")) if p.certain == certain}


# ------------------------------------------------------------ placeholders


@pytest.mark.parametrize("filler", [-1, -9, -99, -999, 999, 9999, 99999])
def test_fillers_are_recognised(make, rng, filler):
    age = np.clip(rng.normal(42, 13, 2000), 18, 90).round()
    age[:40] = filler
    assert found(make, age.astype(int)) == {str(filler): 40}


def test_several_placeholders_at_once(make, rng):
    values = rng.gamma(3, 6, 3000).round(2)
    values[:30], values[30:50], values[50:60] = -1, -999, 9999
    assert found(make, values) == {"-1": 30, "-999": 20, "9999": 10}


def test_ordinary_values_are_not_placeholders(make, rng):
    assert found(make, rng.normal(0, 1, 2000)) == {}
    assert found(make, rng.integers(0, 100, 2000)) == {}  # 99 is just the largest score.
    assert found(make, rng.poisson(1.1, 2000)) == {}
    assert found(make, np.round(rng.normal(3, 2, 2000))) == {}  # Temperatures around zero.
    assert found(make, rng.lognormal(0, 1.5, 2000)) == {}
    assert found(make, rng.choice([-1, 0, 1], 2000)) == {}  # A signed flag.


def test_a_single_natural_minus_one_is_not_a_placeholder(make, rng):
    values = rng.poisson(6, 1000)
    values[0] = -1
    assert found(make, values) == {}


def test_repeated_isolated_value_is_only_a_question(make, rng):
    values = rng.normal(120, 12, 1000).round()
    values[:30] = 0
    assert found(make, values) == {}
    assert found(make, values, certain=False) == {"0": 30}


def test_text_and_date_placeholders(make):
    text = ["red", "blue"] * 45 + ["?"] * 6 + ["unknown"] * 4
    assert found(make, text) == {"?": 6}
    assert found(make, text, certain=False) == {"unknown": 4}
    dates = pd.date_range("2024-01-01", periods=100).strftime("%Y-%m-%d").tolist() + ["1900-01-01"] * 3
    assert found(make, dates) == {"1900-01-01": 3}


def test_placeholders_reach_every_stage(make, rng):
    frame = make_clean(2000, rng)
    frame.loc[:99, "income"] = -999.0
    data = make(frame)
    r = run_analysis(data, as_of=NOW, contract=suggest_contract(profile_table(data.table)))
    assert any(f.check == "placeholders.income" for f in r.decision.warnings)
    column = next(c for c in r.profile.columns if c.name == "income")
    assert (column.hidden_missing, column.usual_min > 0) == (100, True)
    # Counted as missing in the score, and outside the drafted range.
    complete = next(d for d in r.scores.dimensions if d.name == "completeness")
    assert complete.score == pytest.approx(100 * (1 - 100 / (2000 * 13)), abs=1e-3)
    assert any(x.rule_id == "range.income" and x.violations == 100 for x in r.validation.results)
    assert {m.method: m.rows for m in r.anomalies.by_method}["placeholder"] == 100
    assert any("placeholders instead" in e.headline for e in r.explanations)


def test_policy_decides_about_suspicious_values(make, rng):
    frame = make_clean(500, rng)
    frame["income"] = frame["income"].astype(object)
    frame.loc[3, "income"] = "inf"
    data = make(frame)
    strict = GatePolicy(suspicious_values="block")
    assert "infinite.income" in [f.check for f in run_analysis(data, as_of=NOW, policy=strict).decision.blocking]
    assert "infinite.income" in [f.check for f in run_analysis(data, as_of=NOW).decision.warnings]


# ----------------------------------------------------------------- anomalies


def test_long_tails_are_judged_on_a_compressed_scale(make, rng):
    income = rng.lognormal(10.6, 0.45, 5000)
    assert _choose_scale(income) == "logarithm"
    assert _choose_scale(rng.normal(50, 5, 5000)) == "linear"
    assert _choose_scale(rng.normal(0, 5, 5000)) == "linear"  # Negative values: no logarithm.
    result = detect_anomalies(make(pd.DataFrame({"income": income, "k": 1})).table)
    assert result.anomalous_fraction < 0.002


def test_wrong_units_are_still_found_on_a_compressed_scale(make, rng):
    income = rng.lognormal(10.6, 0.45, 5000)
    income[:25] *= 100
    result = detect_anomalies(make(pd.DataFrame({"income": income, "k": 1})).table, AnomalyConfig(methods=["iqr"]))
    assert {r.row for r in result.records} >= set(range(1, 26))
    bound = result.by_feature[0]
    assert bound.scale == "logarithm"
    # The published fence is in the unit of the column.
    assert np.sum(income > bound.upper_bound) == sum(r.details[0].value > bound.upper_bound for r in result.records)


# ------------------------------------------------------------- relationships


def test_relation_strength_is_spearman(make, rng):
    x = rng.normal(size=3000)
    frame = pd.DataFrame({"x": x, "y": np.exp(x) + rng.normal(0, 0.5, 3000), "z": rng.normal(size=3000)})
    r = measure_relationships(make(frame).table)
    expected = stats.spearmanr(frame.x, frame.y).statistic
    assert (r.strongest[0].a, r.strongest[0].b) == ("x", "y")
    assert r.strongest[0].strength == pytest.approx(expected, abs=1e-3)
    assert len(r.strongest) == 1


def test_relation_with_missing_values_uses_complete_pairs(make, rng):
    x = rng.normal(size=4000)
    y = x + rng.normal(0, 1, 4000)
    frame = pd.DataFrame({"x": x, "y": y})
    frame.loc[rng.random(4000) < 0.4, "y"] = None
    r = measure_relationships(make(frame).table)
    assert r.strongest[0].strength == pytest.approx(stats.spearmanr(x, y).statistic, abs=0.03)


def test_shuffled_column_is_found_although_no_column_changed(make, rng):
    reference, current = make_clean(4000, rng), make_clean(4000, rng, 100_000)
    current["monthly_charges"] = rng.permutation(current["monthly_charges"].to_numpy())
    result = compare_tables(make(reference).table, make(current).table)
    assert result.significant_features == result.potential_features == []
    assert result.classification == "significant_drift"
    pair = result.relationships[0]
    assert {pair.a, pair.b} == {"monthly_charges", "plan"}
    assert abs(pair.reference) > 0.8 > 0.1 > abs(pair.current)


def test_unchanged_relations_raise_nothing(make):
    alarms = 0
    for seed in range(20):
        rng = np.random.default_rng([77, seed])
        result = compare_tables(make(make_clean(1000, rng)).table, make(make_clean(1000, rng, 9000)).table)
        alarms += bool(result.relationships)
        assert result.compared_relationships > 40
    assert alarms <= 1


def test_relationships_can_be_switched_off(make, rng):
    a = make(make_clean(500, rng)).table
    result = compare_tables(a, a, DriftConfig(relationships=False))
    assert (result.compared_relationships, result.relationships) == (0, [])


# ------------------------------------------------------------------- leakage


@pytest.mark.parametrize("kind", ["copy", "threshold", "zigzag"])
def test_leaked_label(make, rng, kind):
    frame = make_clean(1500, rng)
    label = frame["churned"].to_numpy()
    if kind == "copy":
        leak = np.where(label == 1, "closed", "open").astype(object)
    elif kind == "threshold":
        leak = label * 10 + rng.random(1500)
    else:  # No correlation, yet a perfect give-away.
        leak = np.where(label == 1, 5.0, rng.choice([0.0, 10.0], 1500)) + rng.random(1500)
    frame["account_state"] = leak
    p = profile_table(make(frame).table, "churned")
    assert [h.column for h in p.leakage] == ["account_state"]
    assert any(o.code == "possible_leakage" for o in p.observations)


def test_leakage_for_a_numeric_label(make, rng):
    frame = make_clean(2000, rng)
    frame["income_eur"] = frame["income"] * 0.92
    p = profile_table(make(frame).table, "income")
    assert [h.column for h in p.leakage] == ["income_eur"]
    assert any(o.code == "redundant_columns" for o in p.observations)


def test_honest_features_are_not_called_leaks(make, rng):
    assert profile_table(make(make_clean(1500, rng)).table, "churned").leakage == []


# --------------------------------------------------------------- categories


def test_share_moved_by_hand():
    assert metrics.share_moved([50, 50], [70, 30]) == pytest.approx(0.2)
    assert metrics.share_moved([10, 0], [0, 10]) == 1
    assert metrics.share_moved([30, 60], [10, 20]) == pytest.approx(0)


def test_moderate_change_of_the_mix_is_reported(make, rng):
    """PSI alone stays below 0.10 here and used to hide this change."""
    a = rng.choice(["web", "store", "phone"], 10_000, p=[0.6, 0.3, 0.1])
    b = rng.choice(["web", "store", "phone"], 10_000, p=[0.7, 0.22, 0.08])
    pad = {"pad": 1}
    result = compare_tables(make(pd.DataFrame({"c": a} | pad)).table, make(pd.DataFrame({"c": b} | pad)).table)
    f = next(f for f in result.features if f.feature == "c")
    assert f.psi < 0.10
    assert f.classification == "potential_drift"
    assert f.share_moved == pytest.approx(0.1, abs=0.02)


def test_placeholders_in_the_reference_do_not_hide_drift(make, rng):
    a = rng.normal(50, 10, 3000)
    a[:60] = 99_999
    b = rng.normal(54, 10, 3000)
    result = compare_tables(make(pd.DataFrame({"x": a, "p": 1})).table, make(pd.DataFrame({"x": b, "p": 1})).table)
    assert next(f for f in result.features if f.feature == "x").classification == "significant_drift"


def test_the_label_is_tested_on_its_own(make, rng):
    """Forty unchanged features must not make the label harder to flag."""
    data = {f"f{i}": rng.normal(size=400) for i in range(40)}
    a = pd.DataFrame(data | {"y": rng.random(400) < 0.30})
    b = pd.DataFrame(data | {"y": rng.random(400) < 0.42})
    alone = compare_tables(make(a[["f0", "y"]]).table, make(b[["f0", "y"]]).table, target_column="y")
    many = compare_tables(make(a).table, make(b).table, target_column="y")
    q = [next(f for f in r.features if f.role == "label").tests[0].q_value for r in (alone, many)]
    assert q[0] == q[1]


def test_losing_half_of_a_rare_class_is_a_label_shift(make):
    """One percent of the rows moves, so no measure of the whole mix notices."""
    a = pd.DataFrame({"y": [1] * 200 + [0] * 9800, "p": 1})
    b = pd.DataFrame({"y": [1] * 80 + [0] * 9920, "p": 1})
    result = compare_tables(make(a).table, make(b).table, target_column="y")
    f = next(f for f in result.features if f.role == "label")
    assert (f.psi < 0.10, f.share_moved < 0.05) == (True, True)
    assert f.class_ratio == pytest.approx(2.5, abs=0.05)
    assert result.label_shift == "significant_drift"
    # The same change in an ordinary column stays small.
    assert compare_tables(make(a).table, make(b).table).classification == "no_significant_drift"


# ------------------------------------------------------------------- reading


def test_one_code_like_value_keeps_the_column_numeric(make):
    text = "a,b\n" + "\n".join(f"{i * 17},x" for i in range(200)) + "\n007,x\n"
    assert make(text).table.schema_of("a").logical_type == "integer"
    postcodes = "a,b\n" + "\n".join(f"{i:05d},x" for i in range(9000, 9300)) + "\n"
    assert make(postcodes).table.schema_of("a").logical_type == "string"


def test_formatted_values_are_explained(make):
    frame = pd.DataFrame(
        {
            "amount": [f"{i * 1234:,}" for i in range(1, 60)],
            "price": [f"${i}.50" for i in range(1, 60)],
            "day": [f"{i % 28 + 1:02d}/03/2024" for i in range(1, 60)],
        }
    )
    p = profile_table(make(frame).table)
    kinds = {c.name: c.formatted_as for c in p.columns}
    assert "thousands" in kinds["amount"]
    assert "currency" in kinds["price"]
    assert "ISO 8601" in kinds["day"]
    assert sum(o.code == "formatted_values" for o in p.observations) == 3


def test_codes_with_leading_zeros_are_not_formatted_numbers(make):
    frame = pd.DataFrame({"zip": [f"{i:05d}" for i in range(1000, 1300)], "k": 1})
    assert profile_table(make(frame).table).columns[0].formatted_as is None


@pytest.mark.parametrize(
    ("values", "kind"),
    [
        ([f"user{i}@example.org" for i in range(60)], "e-mail addresses"),
        ([f"10.0.{i}.7" for i in range(60)], "IP addresses"),
        ([f"+49 30 {1000 + i} {i:02d}" for i in range(60)], "phone numbers"),
        ([f"Street {i}" for i in range(60)], None),
        ([1_600_000_000_000 + i * 977 for i in range(60)], None),  # Milliseconds, not cards.
    ],
)
def test_personal_data_is_named(make, values, kind):
    p = profile_table(make(pd.DataFrame({"x": values, "k": 1})).table)
    assert p.columns[0].personal_data == kind
    assert any(o.code == "personal_data" for o in p.observations) is (kind is not None)


def test_card_numbers_need_a_valid_check_digit(make):
    def with_check_digit(body: str) -> str:
        return next(body + str(d) for d in range(10) if _luhn(body + str(d)))

    cards = [with_check_digit(f"41111111{i:07d}") for i in range(60)]
    assert (
        profile_table(make(pd.DataFrame({"x": cards, "k": 1})).table).columns[0].personal_data == "payment card numbers"
    )
    orders = [str(4_111_111_100_000_000 + i) for i in range(60)]
    assert profile_table(make(pd.DataFrame({"x": orders, "k": 1})).table).columns[0].personal_data is None


def test_a_file_without_a_header_is_noticed(make):
    p = profile_table(make("5.1,3.5,setosa\n" + "4.9,3.0,setosa\n" * 30).table)
    assert any(o.code == "header_looks_like_data" for o in p.observations)


def test_typing_errors():
    assert _one_edit_apart("californa", "california")
    assert _one_edit_apart("caliofrnia", "california")
    assert not _one_edit_apart("austria", "australia")
    counts = {"California": 500, "Californa": 3, "Texas": 400, "Nevada": 200, "Newada": 1, "Canada": 150}
    assert find_typos(counts) == [["Californa", "California"], ["Newada", "Nevada"]]


# --------------------------------------------------------------- expressions


def violations(make, frame, expression, **options):
    contract = Contract.model_validate({"rules": [{"id": "e", "type": "expression", "expression": expression}]})
    return evaluate_contract(make(frame, **options).table, contract, NOW).result.results[0]


def test_date_compared_with_a_text_column_uses_every_row(make):
    """It used to compare all rows with the text of the first one."""
    note = ["2024-01-01"] * 9 + ["2024-06-01"]
    frame = pd.DataFrame({"start": pd.date_range("2024-02-01", periods=10, tz="UTC"), "note": note})
    r = violations(make, frame, "start >= note", parquet=True)
    assert (r.violations, r.evidence[0]["row"]) == (1, 10)
    frame.loc[3, "note"] = "someday"
    assert "cannot be evaluated" in violations(make, frame, "start >= note", parquet=True).actual


def test_infinity_minus_infinity_is_unknown_not_false(make):
    frame = pd.DataFrame({"a": ["inf", "2", "3"], "b": ["inf", "1", "9"]})
    r = violations(make, frame, "a - b > 0")
    assert (r.violations, r.evidence[0]["row"]) == (1, 3)


# ------------------------------------------------------------------- outputs


def test_wide_tables_can_still_be_drafted(make, rng):
    frame = pd.DataFrame(rng.normal(size=(60, 1000)), columns=[f"c{i}" for i in range(1000)])
    contract = suggest_contract(profile_table(make(frame).table))
    assert len(contract.rules) == 4001


def test_reports_show_relations_and_escape_names(make, rng):
    reference, current = make_clean(3000, rng), make_clean(3000, rng, 90_000)
    reference, current = (f.rename(columns={"plan": "<b>plan|x"}) for f in (reference, current))
    current["monthly_charges"] = rng.permutation(current["monthly_charges"].to_numpy())
    result = run_analysis(
        make(current), as_of=NOW, reference=make(reference), config=AnalysisConfig(target_column="churned")
    )
    assert any(f.check.startswith("relationship.") for f in result.decision.warnings)
    context = ReportContext(
        analysis_id="1", dataset="d", version=1, content_hash="h", schema_fingerprint="f", reference="r",
        contract=None, policy="p", engine_version="e", analysed_at="now",
    )  # fmt: skip
    html, text = to_html(result, context), to_markdown(result, context)
    for part in ("Relations that changed", "Strongest relations", "Unusual rows", "was not compared", "(label)"):
        assert part in html
        assert part in text
    assert "<b>plan" not in html
    assert "<b>plan" not in text


def test_result_of_the_previous_release_can_still_be_read(make, rng):
    """Stored analyses never change, so new fields need defaults."""
    from datasentinel_engine.pipeline import AnalysisResult

    a, b = make(make_clean(300, rng)), make(make_clean(300, rng, 900))
    old = run_analysis(b, as_of=NOW, reference=a).model_dump(mode="json")
    for key in ("relationships", "compared_relationships"):
        del old["drift"][key]
    for key in ("relationships", "leakage", "version"):
        del old["profile"][key]
    for column in old["profile"]["columns"]:
        for key in ("placeholders", "usual_min", "usual_max", "formatted_as"):
            del column[key]
    read = AnalysisResult.model_validate(old)
    # A stored profile of an older release is measured again, not trusted.
    again = run_analysis(b, as_of=NOW, reference=a, profile=read.profile)
    assert again.profile.version > read.profile.version


def test_new_category_probability_by_hand():
    # Three equal values among 10 + 10 rows all in the second half: 10/20 * 9/19 * 8/18.
    assert metrics.new_category_p_value(3, 10, 10) == pytest.approx(10 / 20 * 9 / 19 * 8 / 18)
    assert metrics.new_category_p_value(5, 10, 4) == 0


def test_new_category_is_found_in_a_small_file(make, rng):
    a = rng.choice(list("abcdefgh"), 200)
    b = rng.choice(list("abcdefgh"), 200)
    b[:14] = "new"
    result = compare_tables(make(pd.DataFrame({"c": a, "p": 1})).table, make(pd.DataFrame({"c": b, "p": 1})).table)
    f = next(f for f in result.features if f.feature == "c")
    assert f.classification in ("potential_drift", "significant_drift")
    assert [t.name for t in f.tests] == ["Chi-square homogeneity", "New category"]


def test_placeholders_count_as_missing_not_as_movement(make, rng):
    """3% of 99999 used to read as "moved 153 standard deviations"."""
    a = make_clean(4000, rng)
    b = make_clean(4000, rng, 50_000).astype({"region": object})
    b.loc[rng.random(4000) < 0.08, "monthly_charges"] = 99_999
    b.loc[rng.random(4000) < 0.08, "region"] = "?"
    result = compare_tables(make(a).table, make(b).table)
    for name in ("monthly_charges", "region"):
        f = next(f for f in result.features if f.feature == name)
        assert f.classification == "no_significant_drift"
        assert f.missingness.classification == "potential_drift"
        assert f.missingness.current_fraction == pytest.approx(0.08, abs=0.02)
        assert f.missingness.current_placeholders > 200
    assert result.relationships == []


def test_lost_relation_with_the_label_is_found(make, rng):
    """The label no longer depends on the feature, although both look the same."""
    x = rng.normal(size=2000)
    a = pd.DataFrame({"x": x, "noise": rng.normal(size=2000), "y": (x + rng.normal(size=2000) > 1).astype(int)})
    b = a.assign(x=rng.permutation(x))
    result = compare_tables(make(a).table, make(b).table, target_column="y")
    assert [(r.a, r.b) for r in result.relationships] == [("y", "x")]
    assert result.label_shift == "no_significant_drift"
