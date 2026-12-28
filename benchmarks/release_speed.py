"""Is this release slower than an older one?

    git worktree add /tmp/release-1.0 afbe644
    python -m benchmarks.release_speed /tmp/release-1.0/backend

The speed of a cloud machine changes from hour to hour. Both engines therefore
take turns on the same two files, each run in a process of its own.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
ROWS, ROUNDS = 600_000, 4


def measure(engine: str, folder: Path) -> None:
    """Runs in a child process: from the CSV file to the decision, reference already loaded."""
    sys.path[:0] = [engine]
    from datetime import UTC, datetime

    from datasentinel_engine import ENGINE_VERSION
    from datasentinel_engine.contracts import suggest_contract
    from datasentinel_engine.ingestion import ingest_file
    from datasentinel_engine.ingestion.table import Table
    from datasentinel_engine.pipeline import AnalysisConfig, Dataset, run_analysis
    from datasentinel_engine.profiling import profile_table

    from benchmarks.generator import TARGET

    with tempfile.TemporaryDirectory() as temp:

        def load(name: str) -> Dataset:
            stored = Path(temp) / f"{name}.parquet"
            result = ingest_file(folder / f"{name}.csv", f"{name}.csv", stored)
            return Dataset(Table(stored, result.columns), result)

        reference = load("reference")
        contract = suggest_contract(profile_table(reference.table, TARGET))
        started = time.perf_counter()
        run_analysis(
            load("current"), as_of=datetime.now(UTC), reference=reference, contract=contract,
            config=AnalysisConfig(target_column=TARGET),
        )  # fmt: skip
        print(json.dumps({"engine": ENGINE_VERSION, "seconds": round(time.perf_counter() - started, 2)}))


def main() -> None:
    if sys.argv[1] == "--measure":
        measure(sys.argv[2], Path(sys.argv[3]))
        return
    sys.path[:0] = [str(ROOT)]
    from benchmarks.environment import RESULTS, describe
    from benchmarks.generator import make_clean

    runs = []
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        make_clean(ROWS, np.random.default_rng(1)).to_csv(folder / "reference.csv", index=False)
        make_clean(ROWS, np.random.default_rng(2), 1_000_000).to_csv(folder / "current.csv", index=False)
        for _ in range(ROUNDS):
            for engine in (sys.argv[1], str(ROOT / "backend")):
                command = [sys.executable, "-W", "ignore", "-m", "benchmarks.release_speed", "--measure", engine, str(folder)]
                done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
                runs.append(json.loads(done.stdout.splitlines()[-1]))
                print(runs[-1], flush=True)
    result = {"rows": ROWS, "runs": runs, "environment": describe()}
    (RESULTS / "release_speed.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
