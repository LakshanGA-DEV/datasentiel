"""The same questions on real datasets.

    python -m benchmarks.real_data            # downloads about 60 MB once
    DS_BENCHMARK_ENGINE=/path/to/other/backend python -m benchmarks.real_data --output DIR

Six public datasets are downloaded and checked against a hash; nothing is stored
in this repository. Two samples drawn at random from the same dataset differ
only by chance, so any drift reported between them is a false alarm. Then one
known fault is put into the second sample and has to be found.

No contract is used, only a reference: the detectors get no help from rules.
"""

from __future__ import annotations

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_name, "1")

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ENGINE = os.environ.get("DS_BENCHMARK_ENGINE", str(ROOT / "backend"))
sys.path[:0] = [str(ROOT), ENGINE]

from datasentinel_engine import ENGINE_VERSION
from datasentinel_engine.anomaly import AnomalyConfig
from datasentinel_engine.pipeline import AnalysisConfig, run_analysis

from benchmarks.detection import AS_OF, DRIFTED, _load
from benchmarks.environment import RESULTS, describe

CACHE = Path(os.environ.get("DS_BENCHMARK_CACHE", Path.home() / ".cache" / "datasentinel-benchmarks"))
FIRST_SEED = 960_000
ROWS, CLEAN_SEEDS, FAULT_SEEDS = 5_000, 50, 25

SEABORN = ("https://github.com/mwaskom/seaborn-data", "71e2436a092d714350de0fc409ca8a8714e7e78f")
UCI = ("https://github.com/jbrownlee/Datasets", "d20fcb6402ae34e653d4513b00f39257bb37ed7f")
ADULT = [
    "age", "workclass", "fnlwgt", "education", "education_num", "marital_status", "occupation", "relationship",
    "race", "sex", "capital_gain", "capital_loss", "hours_per_week", "country", "income",
]  # fmt: skip
WINE = [
    "fixed_acidity", "volatile_acidity", "citric_acid", "residual_sugar", "chlorides", "free_sulfur_dioxide",
    "total_sulfur_dioxide", "density", "ph", "sulphates", "alcohol", "quality",
]  # fmt: skip
#: name -> (repository, file, SHA-256, column names when the file has no header)
SOURCES: dict[str, tuple[tuple[str, str], str, str, list[str] | None]] = {
    "diamonds": (SEABORN, "diamonds.csv", "9574730b03aba241d899c4a97511c5061b19358fab89510774fb6c24168345c4", None),
    "taxis": (SEABORN, "taxis.csv", "08d6d71784dbaa2651fee37fc03389754194c05d72d2d19cbc2c799dea6ac09d", None),
    "adult": (UCI, "adult-all.csv", "21e0ea2f925a00338929a8c86c27354c72ac1c79819bcca81c7d91c3d64218c2", ADULT),
    "wine": (UCI, "winequality-white.csv", "659d419fff887f225bf977d20520bb64a64cae203e460087f809721d4430ba27", WINE),
    "mammography": (UCI, "mammography.csv", "7d3dea3f075f30bbdbb8980e7725684059b4fe3d0f850fadd0f635f6993d8730", [*(f"feature_{i}" for i in range(1, 7)), "class"]),
}
FLIGHTS = ("nycflights13", "0.0.3", "nycflights13/data/flights.csv.zip", "b6b5560eeae070d89916f5d6b7019179c07d97cef3a61db0887ca9cf78a7ad5d")
#: Dates and row labels: every method leaves them out.
IGNORED = {"flights": ["time_hour", "tailnum"], "taxis": ["pickup", "dropoff"]}

FILLERS = [-1, -9, -99, -999, 999, 9999, 99999]
KINDS = (
    "missing_spike", "duplicate_rows", "numeric_shift", "categorical_shift", "unseen_category",
    "placeholder", "unit_error", "broken_relation",
)  # fmt: skip
Record = dict[str, Any]


# ------------------------------------------------------------------ sources


def _checked(path: Path, sha256: str) -> Path:
    found = hashlib.sha256(path.read_bytes()).hexdigest()
    if found != sha256:
        raise SystemExit(f"{path} has SHA-256 {found}, expected {sha256}. Delete it and try again.")
    return path


def _from_git(repository: tuple[str, str], name: str) -> Path:
    url, commit = repository
    folder = CACHE / commit
    if not (folder / name).is_file():
        folder.mkdir(parents=True, exist_ok=True)
        for command in (["init", "-q"], ["fetch", "-q", "--depth", "1", url, commit], ["checkout", "-q", commit, "--", name]):
            subprocess.run(["git", "-C", str(folder), *command], check=True)
    return folder / name


def _flights() -> Path:
    package, version, member, _ = FLIGHTS
    folder = CACHE / f"{package}-{version}"
    if not folder.exists():
        folder.mkdir(parents=True)
        subprocess.run(
            [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--no-binary", ":all:", f"{package}=={version}",
             "-d", str(folder)], check=True,
        )  # fmt: skip
    import tarfile

    target = folder / "flights.csv.zip"
    if not target.exists():
        with tarfile.open(next(folder.glob("*.tar.gz"))) as archive:
            source = archive.extractfile(f"{package}-{version}/{member}")
            assert source is not None
            target.write_bytes(source.read())
    return target


@lru_cache
def dataset(name: str) -> pd.DataFrame:
    options: dict[str, Any] = {"skipinitialspace": True, "low_memory": False}
    if name == "flights":
        with zipfile.ZipFile(_checked(_flights(), FLIGHTS[3])) as archive:
            frame = pd.read_csv(archive.open(archive.namelist()[0]), **options)
    else:
        repository, file, sha256, names = SOURCES[name]
        path = _checked(_from_git(repository, file), sha256)
        frame = pd.read_csv(path, header=None if names else "infer", names=names, **options)
    return frame.drop(columns=[c for c in IGNORED.get(name, []) if c in frame.columns])


NAMES = (*SOURCES, "flights")


# ------------------------------------------------------------------- faults


def _numeric(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if pd.api.types.is_numeric_dtype(frame[c]) and frame[c].nunique() > 20]


def _categorical(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if not pd.api.types.is_numeric_dtype(frame[c]) and 2 <= frame[c].nunique() <= 50]


def _positive(frame: pd.DataFrame) -> list[str]:
    """Amounts and measures. Zero times a thousand is no error."""
    return [c for c in _numeric(frame) if (frame[c] > 0).mean() > 0.95]


def _related(frame: pd.DataFrame) -> list[str]:
    """Only a column that is related to another one can lose a relation."""
    numeric = _numeric(frame)
    strongest = frame[numeric].rank().corr().abs().where(~np.eye(len(numeric), dtype=bool)).max()
    return sorted(strongest[strongest >= 0.3].index)


def inject(kind: str, frame: pd.DataFrame, rng: np.random.Generator) -> tuple[pd.DataFrame, str | None, np.ndarray]:
    """Change a copy. Returns it with the changed column and the rows that are wrong."""
    frame, rows = frame.reset_index(drop=True), len(frame)
    bad = np.zeros(rows, dtype=bool)
    numeric, categorical = _numeric(frame), _categorical(frame)
    # A dataset without categories gets the numeric version of the fault.
    column = str(rng.choice(categorical if kind in ("categorical_shift", "unseen_category") else numeric))
    if kind == "missing_spike":
        column = str(rng.choice([*numeric, *categorical]))
        frame[column] = frame[column].astype(object).where(rng.random(rows) >= rng.uniform(0.08, 0.35), None)
    elif kind == "duplicate_rows":
        column = ""
        count = int(rng.uniform(0.02, 0.15) * rows)
        frame.iloc[rng.choice(rows, count, replace=False)] = frame.iloc[rng.choice(rows, count)].to_numpy()
    elif kind == "numeric_shift":
        values = frame[column].astype(float)
        frame[column] = (values + rng.uniform(0.35, 1.0) * values.std()).round(4)
    elif kind == "categorical_shift":
        winner = rng.choice(sorted(frame[column].dropna().unique()))
        frame.loc[rng.random(rows) < rng.uniform(0.15, 0.4), column] = winner
    elif kind == "unseen_category":
        frame.loc[rng.random(rows) < rng.uniform(0.02, 0.15), column] = "unlisted"
    elif kind == "placeholder":
        low, high = frame[column].min(), frame[column].max()
        # Inside the range of the column nobody could tell a filler from a value.
        filler = float(rng.choice([f for f in FILLERS if not low <= f <= high]))
        bad = rng.random(rows) < rng.uniform(0.005, 0.04)
        frame[column] = frame[column].astype(float).mask(bad, filler)
    elif kind == "unit_error":
        column = str(rng.choice(_positive(frame)))
        bad = (rng.random(rows) < rng.uniform(0.005, 0.04)) & (frame[column] > 0).to_numpy()
        frame[column] = frame[column].astype(float).mask(bad, frame[column] * 1000)
    elif kind == "broken_relation":
        column = str(rng.choice(_related(frame)))
        frame[column] = rng.permutation(frame[column].to_numpy())
    return frame, column or None, bad


def supports(name: str, kind: str) -> bool:
    head = dataset(name).head(20_000)
    if kind == "broken_relation":
        return bool(_related(head))
    if kind == "unit_error":
        return bool(_positive(head))
    return kind not in ("categorical_shift", "unseen_category") or bool(_categorical(head))


# --------------------------------------------------------------- evaluation


def _evaluate(job: tuple[str, str, int]) -> Record:
    name, kind, seed = job
    full = dataset(name)
    rng = np.random.default_rng([seed, *name.encode(), *kind.encode()])
    size = min(ROWS, len(full) // 2)
    order = rng.permutation(len(full))[: 2 * size]
    reference, current = full.iloc[order[:size]], full.iloc[order[size:]].reset_index(drop=True)
    column, bad = None, np.zeros(size, dtype=bool)
    if kind != "clean":
        current, column, bad = inject(kind, current, rng)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        before, after = _load(reference, folder, "reference"), _load(current, folder, "current")
        started = time.perf_counter()
        result = run_analysis(
            after, as_of=AS_OF, reference=before, config=AnalysisConfig(anomalies=AnomalyConfig(max_records=1000))
        )
        seconds = time.perf_counter() - started
    drift = result.drift
    assert drift is not None and result.anomalies is not None
    drifted = {f.feature for f in drift.features if f.classification in DRIFTED} | set(drift.missingness_drift)
    changed = {c.column for c in drift.schema_changes}
    pairs = [{r.a, r.b} for r in getattr(drift, "relationships", [])]
    fillers = {c.name for c in result.profile.columns if any(p.certain for p in getattr(c, "placeholders", []))}
    checks = {f.check for f in [*result.decision.blocking, *result.decision.warnings]}
    hit = np.zeros(size, dtype=bool)
    hit[[r.row - 1 for r in result.anomalies.records]] = True
    complete = result.anomalies.records_shown == result.anomalies.anomalous_rows
    if kind == "duplicate_rows":
        found = "duplicates" in checks
    elif kind == "broken_relation":
        found = any(column in p for p in pairs)
    elif kind == "placeholder":
        found = column in fillers | drifted | changed
    elif kind == "unit_error":
        found = column in drifted | {f.feature for f in result.anomalies.by_feature if f.count >= 0.5 * bad.sum()}
    else:
        found = column in drifted | changed
    return {
        "dataset": name, "kind": kind, "seed": seed, "rows": size, "column": column, "found": bool(found) if column or kind == "duplicate_rows" else None,
        # Drift named in columns that nobody touched. A broken relation may move nothing else.
        "wrong_columns": len(drifted - {column}), "columns": drift.compared_features,
        "wrong_pairs": sum(column not in p for p in pairs) if kind != "duplicate_rows" else 0,
        "row_tp": int((hit & bad).sum()) if complete else None, "row_fp": int((hit & ~bad).sum()) if complete else None,
        "row_fn": int((~hit & bad).sum()) if complete else None, "seconds": round(seconds, 3),
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--first-seed", type=int, default=FIRST_SEED)
    parser.add_argument("--output", type=Path, default=RESULTS)
    args = parser.parse_args()
    clean, faulty = (2, 1) if args.quick else (CLEAN_SEEDS, FAULT_SEEDS)
    jobs = [
        (name, kind, args.first_seed + i)
        for name in NAMES
        for kind in ("clean", *KINDS)
        if supports(name, kind)
        for i in range(clean if kind == "clean" else faulty)
    ]
    environment, started = describe(), time.time()
    with ProcessPoolExecutor() as pool:
        records = list(pool.map(_evaluate, jobs, chunksize=5))
    args.output.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(args.output / "real_data.csv", index=False)
    meta = {
        "engine": ENGINE_VERSION, "first_seed": args.first_seed, "samples": len(jobs), "rows": ROWS,
        "clean_seeds": clean, "fault_seeds": faulty, "wall_seconds": round(time.time() - started, 1),
        "sources": {n: {"rows": len(dataset(n)), "columns": dataset(n).shape[1]} for n in NAMES}, "environment": environment,
    }  # fmt: skip
    (args.output / "real_data.json").write_text(json.dumps(meta, indent=2) + "\n")
    table = pd.DataFrame(records)
    print(table[table.kind != "clean"].groupby("kind").found.mean())
    print("clean: any wrong column", (table[table.kind == "clean"].wrong_columns > 0).mean(),
          "any wrong pair", (table[table.kind == "clean"].wrong_pairs > 0).mean())  # fmt: skip


if __name__ == "__main__":
    main()
