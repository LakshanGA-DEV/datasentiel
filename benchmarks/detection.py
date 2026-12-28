"""Score the detectors against injected faults.

    python -m benchmarks.detection            # published configuration
    python -m benchmarks.detection --quick    # a few seeds, to try it out

Every sample is written as CSV and goes through the complete pipeline:
ingestion, profile, a contract drafted from the reference, drift, anomalies and
the quality gate with its default policy. Each sample has its own reference,
drawn independently from the same distribution. Writes one row per decision to
``results/detection_decisions.csv`` and one per sample to ``detection_samples.csv``.
"""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import argparse
import json
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
#: Set DS_BENCHMARK_ENGINE to the ``backend`` folder of another release to measure that one.
ENGINE = os.environ.get("DS_BENCHMARK_ENGINE", str(ROOT / "backend"))
sys.path[:0] = [str(ROOT), ENGINE]

from datasentinel_engine.anomaly import AnomalyConfig
from datasentinel_engine.contracts.suggest import suggest_contract
from datasentinel_engine.drift.detector import DriftClass
from datasentinel_engine.ingestion import ingest_file
from datasentinel_engine.ingestion.table import Table
from datasentinel_engine.pipeline import AnalysisConfig, AnalysisResult, Dataset, run_analysis
from datasentinel_engine.profiling import profile_table

from benchmarks.config import CATEGORICAL, FIRST_SEED, NUMERIC, QUICK_DETECTION, Detection
from benchmarks.environment import RESULTS, describe
from benchmarks.generator import FAULTS, TARGET, make_clean, make_sample

AS_OF = datetime(2026, 1, 1, tzinfo=UTC)
DRIFTED = (DriftClass.POTENTIAL, DriftClass.SIGNIFICANT)
#: Fault kinds that change the distribution of one column.
SHIFTS = ("numeric_shift", "numeric_spread", "categorical_shift", "unseen_category", "class_imbalance")
Record = dict[str, Any]


def _load(frame: pd.DataFrame, folder: Path, name: str) -> Dataset:
    source, stored = folder / f"{name}.csv", folder / f"{name}.parquet"
    frame.to_csv(source, index=False)
    result = ingest_file(source, source.name, stored)
    return Dataset(Table(stored, result.columns), result)


# --------------------------------------------------------------- baselines


def _values(frame: pd.DataFrame, column: str) -> pd.Series:
    values = frame[column].dropna()
    return values.astype(float) if column in NUMERIC else values.astype(str)


def _unadjusted_tests(reference: pd.DataFrame, current: pd.DataFrame, column: str) -> tuple[bool, float]:
    """One KS or chi-square test per column at p < 0.05, the common starting point."""
    a, b = _values(reference, column), _values(current, column)
    if column in NUMERIC:
        p = stats.ks_2samp(a, b).pvalue
    else:
        counts = pd.concat([a.value_counts(), b.value_counts()], axis=1).fillna(0)
        p = 1.0 if len(counts) < 2 else stats.chi2_contingency(counts.to_numpy(), correction=False).pvalue
    return bool(p < 0.05), float(1 - p)


def _psi_only(reference: pd.DataFrame, current: pd.DataFrame, column: str) -> tuple[bool, float]:
    """PSI at 0.10 on ten reference deciles, as commonly written, with shares floored at 0.0001."""
    a, b = _values(reference, column), _values(current, column)
    if column in NUMERIC:
        edges = np.unique(np.quantile(a, np.linspace(0, 1, 11)))
        edges[0], edges[-1] = -np.inf, np.inf
        p, q = np.histogram(a, edges)[0] / len(a), np.histogram(b, edges)[0] / len(b)
    else:
        both = pd.concat([a.value_counts(True), b.value_counts(True)], axis=1).fillna(0)
        p, q = both.to_numpy().T
    p, q = np.maximum(p, 1e-4), np.maximum(q, 1e-4)
    psi = float(np.sum((q - p) * np.log(q / p)))
    return psi >= 0.10, psi


# ------------------------------------------------------------- one sample


def _drift_verdicts(result: AnalysisResult) -> dict[str, tuple[bool, float]]:
    assert result.drift is not None
    verdicts = {}
    for f in result.drift.features:
        verdicts[f.feature] = (f.classification in DRIFTED, max(f.psi or 0.0, f.wasserstein_normalized or 0.0))
    return verdicts


def _evaluate(job: tuple[str, int, int, str | None]) -> tuple[Record, list[Record]]:
    kind, rows, seed, keep = job
    if kind.startswith("shift:"):
        rng = np.random.default_rng([seed, rows, 77])
        frame = make_clean(rows, rng, first_id=1_000_000)
        strength = float(kind.split(":")[1])
        # The population value, so that a shift of 0 is exactly no shift.
        sd = float(np.sqrt((np.exp(0.45**2) - 1) * np.exp(2 * 10.6 + 0.45**2)))
        frame["income"] = (frame["income"] + strength * sd).round(2)
        sample_faults = []
    else:
        sample = make_sample(kind, rows, seed)
        frame, sample_faults = sample.frame, sample.faults
    reference = make_clean(rows, np.random.default_rng([seed, rows, 1]))

    if keep and (kind in SHIFTS or kind == "clean" or kind.startswith("shift:")):
        columns = [*NUMERIC, *CATEGORICAL]
        stem = f"{kind.replace(':', '=')}__{rows}__{seed}"
        reference[columns].to_parquet(Path(keep) / f"{stem}__reference.parquet")
        frame[columns].to_parquet(Path(keep) / f"{stem}__current.parquet")

    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        before = _load(reference, folder, "reference")
        contract = suggest_contract(profile_table(before.table, TARGET))
        started = time.perf_counter()
        after = _load(frame, folder, "current")
        result = run_analysis(
            after, as_of=AS_OF, contract=contract, reference=before,
            config=AnalysisConfig(target_column=TARGET, anomalies=AnomalyConfig(max_records=1000)),
        )  # fmt: skip
        elapsed = time.perf_counter() - started

    base = {"kind": kind, "rows": rows, "seed": seed}
    truth = {f.kind: f for f in sample_faults}
    decisions: list[Record] = []

    def judge(detector: str, target: str, unit: str | None, actual: bool, verdict: tuple[bool, float | None]) -> None:
        decisions.append(
            base | {"detector": detector, "fault": target, "unit": unit, "actual": actual,
                    "flagged": bool(verdict[0]), "score": verdict[1]}
        )  # fmt: skip

    assert result.drift is not None and result.validation is not None and result.anomalies is not None
    drift = result.drift
    present = [c for c in (*NUMERIC, *CATEGORICAL) if c in frame.columns]

    # Distribution changes, per column.
    if kind in SHIFTS or kind in ("clean", "multiple") or kind.startswith("shift:"):
        verdicts = _drift_verdicts(result)
        changed = {f.column for f in sample_faults if f.kind in SHIFTS}
        if kind.startswith("shift:"):
            changed = {"income"}
        # A gap or a duplicated block is another kind of fault in the same sample, not a change of this column.
        for column in present:
            ours = verdicts.get(column, (False, 0.0))
            for detector, verdict in (
                ("datasentinel", ours),
                ("unadjusted tests", _unadjusted_tests(reference, frame, column)),
                ("PSI only", _psi_only(reference, frame, column)),
            ):
                judge(detector, "distribution", column, column in changed, verdict)

    # Missing values, per column.
    if kind in ("missing_spike", "clean", "multiple"):
        gaps = dict(drift.missingness_by_column())
        for column in present:
            judge("datasentinel", "missing_spike", column,
                  "missing_spike" in truth and truth["missing_spike"].column == column,
                  (column in drift.missingness_drift, abs(gaps[column].difference) if column in gaps else 0.0))  # fmt: skip

    # Duplicates, schema and the class balance, per dataset.
    if kind in ("duplicate_rows", "clean", "multiple"):
        found = any(f.check == "duplicates" for f in [*result.decision.blocking, *result.decision.warnings])
        judge("datasentinel", "duplicate_rows", None, "duplicate_rows" in truth, (found, result.profile.duplicate_fraction))
    if kind in ("schema_change", "clean"):
        fault = truth.get("schema_change")
        named = {c.column for c in drift.schema_changes}
        judge("datasentinel", "schema_change", None, fault is not None, (fault.column in named if fault else bool(named), None))

    # A relation that broke, and a column that gives the label away. Release 1.0 had neither check.
    if kind in ("broken_relation", "clean"):
        fault = truth.get("broken_relation")
        pairs = [{r.a, r.b} for r in getattr(drift, "relationships", [])]
        hit = any(fault.column in p for p in pairs) if fault else bool(pairs)
        judge("datasentinel", "broken_relation", None, fault is not None, (hit, None))
    if kind in ("leaked_label", "clean"):
        fault = truth.get("leaked_label")
        named = {h.column for h in getattr(result.profile, "leakage", [])}
        judge("datasentinel", "leaked_label", None, fault is not None, (fault.column in named if fault else bool(named), None))

    # Impossible values: per column by contract, per row by anomaly detection.
    if kind in ("invalid_values", "clean"):
        fault = truth.get("invalid_values")
        broken = {r.column for r in result.validation.results if r.status == "fail" and r.rule_type == "value_range"}
        for column in ("age", "income", "monthly_charges", "support_calls"):
            judge("datasentinel", "invalid_values", column, fault is not None and fault.column == column, (column in broken, None))

    row = base | {
        "status": result.decision.status.value,
        "score": result.decision.quality_score,
        "seconds": round(elapsed, 4),
        "strength": sample_faults[0].strength if len(sample_faults) == 1 else None,
        "column": sample_faults[0].column if len(sample_faults) == 1 else None,
        "injected": len(sample_faults),
    }
    if kind in ("invalid_values", "clean"):
        a = result.anomalies
        assert a.records_shown == a.anomalous_rows, "raise max_records"
        bad = np.zeros(rows, dtype=bool)
        if kind == "invalid_values":
            fault = truth["invalid_values"]
            value = {"age": -1, "income": -999.0, "monthly_charges": 99_999.0, "support_calls": -5}[str(fault.column)]
            bad = (frame[fault.column] == value).to_numpy()
        hit = np.zeros(rows, dtype=bool)
        hit[[r.row - 1 for r in a.records]] = True
        row |= {"row_tp": int((hit & bad).sum()), "row_fp": int((hit & ~bad).sum()),
                "row_fn": int((~hit & bad).sum()), "row_tn": int((~hit & ~bad).sum())}  # fmt: skip
    return row, decisions


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--keep-samples", metavar="DIR", help="also store the samples, for evidently_baseline.py")
    parser.add_argument("--no-shifts", action="store_true", help="leave out the sensitivity curve")
    parser.add_argument("--output", type=Path, default=RESULTS)
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    args = parser.parse_args()
    config = QUICK_DETECTION if args.quick else Detection()
    if args.keep_samples:
        Path(args.keep_samples).mkdir(parents=True, exist_ok=True)

    jobs: list[tuple[str, int, int, str | None]] = []
    for rows in config.rows:
        for kind in ("clean", *FAULTS, "multiple"):
            count = config.clean_seeds if kind == "clean" else config.seeds
            jobs += [(kind, rows, FIRST_SEED + i, args.keep_samples) for i in range(count)]
        for shift in config.shifts if not args.no_shifts else ():
            jobs += [(f"shift:{shift}", rows, FIRST_SEED + 50_000 + i, args.keep_samples) for i in range(config.shift_seeds)]

    environment = describe()  # The revision that is being measured, not the one checked out at the end.
    started, samples, decisions = time.time(), [], []
    with ProcessPoolExecutor(args.workers) as pool:
        for done, (sample, judged) in enumerate(pool.map(_evaluate, jobs, chunksize=4), 1):
            samples.append(sample)
            decisions += judged
            if done % 200 == 0:
                print(f"{done}/{len(jobs)} samples, {time.time() - started:.0f} s", flush=True)

    args.output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(samples).to_csv(args.output / "detection_samples.csv", index=False)
    pd.DataFrame(decisions).to_csv(args.output / "detection_decisions.csv.gz", index=False, float_format="%.6g")
    meta = {"config": asdict(config), "first_seed": FIRST_SEED, "samples": len(jobs),
            "wall_seconds": round(time.time() - started, 1), "environment": environment}  # fmt: skip
    (args.output / "detection_run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{len(jobs)} samples in {time.time() - started:.0f} s")


if __name__ == "__main__":
    main()
