"""Time, peak memory and throughput of every stage.

    python -m benchmarks.performance           # published configuration, needs about 3 GB of RAM
    python -m benchmarks.performance --quick

Each run is a fresh process. Linux resets the peak-memory counter between the
stages, so a peak belongs to its own stage. Files are generated beforehand and
their creation is not timed. No sampling takes place anywhere: every row counts.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

import numpy as np
import pandas as pd

from benchmarks.config import QUICK_PERFORMANCE, Performance
from benchmarks.environment import RESULTS, describe
from benchmarks.generator import TARGET, make_clean

STAGES = ("ingest", "profile", "validate", "drift", "anomalies", "gate")


def _memory_mb(field: str) -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            return int(line.split()[1]) / 1024
    raise RuntimeError(f"{field} is not available")


def write_files(folder: Path, rows: int, columns: int) -> None:
    """A reference and a current file. Wide tables repeat the feature columns with new values."""
    for number, name in enumerate(("reference", "current")):
        path, step = folder / f"{name}.csv", 200_000
        for start in range(0, rows, step):
            rng = np.random.default_rng([number, start, rows, columns])
            size = min(step, rows - start)
            frame = make_clean(size, rng, first_id=start + 1)
            block = 1
            while frame.shape[1] < columns:
                extra = make_clean(size, rng).drop(columns=["customer_id", "signup_date", TARGET])
                room = columns - frame.shape[1]
                frame = pd.concat([frame, extra.iloc[:, :room].add_suffix(f"_{block}")], axis=1)
                block += 1
            frame.to_csv(path, index=False, header=start == 0, mode="w" if start == 0 else "a")


def measure(folder: Path) -> dict[str, object]:
    """Runs in a process of its own; see ``main``."""
    from datasentinel_engine.anomaly import detect_anomalies
    from datasentinel_engine.contracts.evaluator import evaluate_contract
    from datasentinel_engine.contracts.suggest import suggest_contract
    from datasentinel_engine.drift import compare_tables
    from datasentinel_engine.gate import GatePolicy, decide
    from datasentinel_engine.ingestion import ingest_file
    from datasentinel_engine.ingestion.table import Table
    from datasentinel_engine.profiling import profile_table
    from datasentinel_engine.scoring import score_quality

    def load(name: str) -> tuple[Table, object]:
        result = ingest_file(folder / f"{name}.csv", f"{name}.csv", folder / f"{name}.parquet")
        return Table(folder / f"{name}.parquet", result.columns), result

    reference, _ = load("reference")
    contract = suggest_contract(profile_table(reference, TARGET))
    seconds: dict[str, float] = {}
    peak: dict[str, float] = {}

    def timed(stage, work):  # type: ignore[no-untyped-def]
        Path("/proc/self/clear_refs").write_text("5")
        started = time.perf_counter()
        value = work()
        seconds[stage] = time.perf_counter() - started
        peak[stage] = _memory_mb("VmHWM")
        return value

    table, ingest = timed("ingest", lambda: load("current"))
    profile = timed("profile", lambda: profile_table(table, TARGET))
    outcome = timed("validate", lambda: evaluate_contract(table, contract, datetime(2026, 1, 1, tzinfo=UTC)))
    drift = timed("drift", lambda: compare_tables(reference, table, target_column=TARGET))
    anomalies = timed(
        "anomalies",
        lambda: detect_anomalies(table, exclude=set(profile.potential_identifiers), violating_rows=outcome.violating_rows),
    )

    def judge() -> object:
        policy = GatePolicy()
        score = score_quality(profile, ingest, outcome, drift, policy.weights)
        return decide(policy, profile=profile, ingest=ingest, score=score, contract=outcome.result, drift=drift, anomalies=anomalies)

    decision = timed("gate", judge)
    return {"rows": table.num_rows, "columns": len(table.columns), "seconds": seconds, "peak_mb": peak,
            "status": decision.status.value}  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--output", type=Path, default=RESULTS)
    parser.add_argument("--measure", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.measure:
        print(json.dumps(measure(args.measure)))
        return

    config = QUICK_PERFORMANCE if args.quick else Performance()
    baseline = float(
        subprocess.run(
            [sys.executable, "-c", "import sys; sys.path[:0]=['.','backend']; import datasentinel_engine.pipeline;"
             "from benchmarks.performance import _memory_mb; print(_memory_mb('VmRSS'))"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    )  # fmt: skip
    cases = [(name, "rows", rows, 13) for name, rows in config.sizes]
    cases += [("", "columns", 100_000, columns) for columns in config.widths]
    records = []
    for name, series, rows, columns in cases:
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            write_files(folder, rows, columns)
            megabytes = (folder / "current.csv").stat().st_size / 1024**2
            for repeat in range(config.repeats):
                out = subprocess.run(
                    [sys.executable, "-m", "benchmarks.performance", "--measure", temp],
                    cwd=ROOT, capture_output=True, text=True, check=False,
                )  # fmt: skip
                if out.returncode:
                    raise SystemExit(out.stderr)
                result = json.loads(out.stdout.splitlines()[-1])
                assert result["rows"] == rows, "rows were lost"
                for stage in STAGES:
                    records.append({"size": name, "series": series, "rows": rows, "columns": columns,
                                    "file_mb": round(megabytes, 1), "repeat": repeat, "stage": stage,
                                    "seconds": round(result["seconds"][stage], 5),
                                    "peak_mb": round(result["peak_mb"][stage], 1)})  # fmt: skip
                total = sum(result["seconds"].values())
                print(f"{rows:>9,} rows x {columns:<3} run {repeat + 1}: {total:7.2f} s, "
                      f"peak {max(result['peak_mb'].values()):,.0f} MB, {result['status']}", flush=True)  # fmt: skip

    args.output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(args.output / "performance_runs.csv", index=False)
    meta = {"config": asdict(config), "idle_mb": round(baseline, 1), "environment": describe()}
    (args.output / "performance_run.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
