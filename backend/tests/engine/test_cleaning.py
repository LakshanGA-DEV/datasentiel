"""The repair script is run for real: on a damaged file, and on one with hostile names."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import pandas as pd
from benchmarks.generator import make_clean

from datasentinel_engine.cleaning import cleaning_plan
from datasentinel_engine.profiling import profile_table


def run(tmp_path, make, data, target=None):
    dataset = make(data)
    plan = cleaning_plan(
        profile_table(dataset.table, target), "raw v1", dataset.ingest.delimiter, dataset.ingest.encoding
    )
    script, source, cleaned = tmp_path / "clean.py", tmp_path / "in.csv", tmp_path / "out.csv"
    script.write_text(plan.script, encoding="utf-8")
    if isinstance(data, pd.DataFrame):
        data.to_csv(source, index=False)
    else:
        source.write_text(data, encoding="utf-8")
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(script), str(source), str(cleaned)], capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 0, done.stderr
    return plan, cleaned, done.stdout


def test_a_damaged_file_comes_back_repaired(tmp_path, make):
    rng = np.random.default_rng(3)
    frame = make_clean(1000, rng).astype({"income": object, "usage_gb": object})
    frame.loc[:29, "income"] = -999
    frame.loc[30:34, "income"] = "n/a?"
    frame.loc[40:42, "usage_gb"] = "inf"
    frame.loc[50:59, "region"] = " North"
    frame.loc[60:69, "channel"] = "?"
    frame["postcode"] = [f"{i % 900 + 1000:05d}" for i in range(1000)]
    frame["turnover"] = [f"{i * 1234:,}" for i in range(1000)]
    frame["share"] = [f"{i % 97}%" for i in range(1000)]
    frame = pd.concat([frame, frame.head(25)])
    plan, cleaned, output = run(tmp_path, make, frame)
    assert "1,025 rows read, 1,000 written" in output

    before, after = profile_table(make(frame).table), profile_table(make(cleaned.read_text()).table)
    assert (before.duplicate_rows, after.duplicate_rows) == (25, 0)
    for profile, dirty in ((before, True), (after, False)):
        assert any(c.hidden_missing for c in profile.columns) is dirty
        assert any(c.invalid_count for c in profile.columns) is dirty
        assert any(c.numeric and c.numeric.infinite for c in profile.columns) is dirty
        assert any(c.categorical and c.categorical.inconsistent_count for c in profile.columns) is dirty
    kinds = {c.name: c.logical_type.value for c in after.columns}
    assert (kinds["postcode"], kinds["turnover"], kinds["share"]) == ("string", "integer", "float")
    # Nothing else changed: ages and dates are what they were.
    result = pd.read_csv(cleaned)
    assert result["age"].tolist() == make_clean(1000, np.random.default_rng(3))["age"].tolist()
    assert result["age"].dtype == "int64"


def test_a_clean_file_passes_through_unchanged(tmp_path, make):
    frame = make_clean(300, np.random.default_rng(4))
    plan, cleaned, _ = run(tmp_path, make, frame)
    assert [s for s in plan.steps if s.active] == []
    pd.testing.assert_frame_equal(pd.read_csv(cleaned), pd.read_csv(tmp_path / "in.csv"))


def test_names_and_values_cannot_become_code(tmp_path, make):
    marker = tmp_path / "owned"
    evil = f"""x\"\"\"\n'); open({str(marker)!r}, 'w'); ('"""
    frame = pd.DataFrame(
        {
            evil: [f"North{i % 3}" for i in range(97)] + [" north0", "?", "?"],
            "only": [f"'''); open({str(marker)!r}, 'w') #\n"] * 100,
        }
    )
    dataset = make(frame, parquet=True)
    plan = cleaning_plan(profile_table(dataset.table), evil, ",", "utf-8-sig")
    assert any(s.column == evil for s in plan.steps)
    source, script = tmp_path / "in.parquet", tmp_path / "clean.py"
    frame.to_parquet(source, index=False)
    script.write_text(plan.script, encoding="utf-8")
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", str(script), str(source), str(tmp_path / "out.parquet")],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert not marker.exists()
    # Suggestions are comments. A line break in a name must not end the comment.
    comments = plan.script[plan.script.index("# Your decision") :]
    assert "\n'); open(" not in comments


def test_doubtful_repairs_stay_switched_off(make):
    rng = np.random.default_rng(5)
    frame = make_clean(600, rng)
    frame["state"] = ["California"] * 400 + ["Nevada"] * 198 + ["Californa"] * 2
    frame["empty"] = None
    frame["same"] = 1
    frame["outcome"] = frame["churned"] * 7
    plan = cleaning_plan(profile_table(make(frame).table, "churned"))
    off = {(s.title.split(" that ")[-1], s.column) for s in plan.steps if not s.active}
    assert ("Correct likely typing errors", "state") in off
    assert {("is always empty", "empty"), ("has a single value", "same"), ("gives the label away", "outcome")} <= off
    assert not [s for s in plan.steps if s.active]
