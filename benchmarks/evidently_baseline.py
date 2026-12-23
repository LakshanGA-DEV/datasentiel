"""Judge the stored samples with Evidently's default drift methods.

Evidently needs pandas 2 and DataSentinel uses pandas 3, so this runs in an
environment of its own:

    python -m venv /tmp/evidently && /tmp/evidently/bin/pip install "evidently==0.7.23" "pandas<3" pyarrow
    python -m benchmarks.detection --keep-samples /tmp/samples
    /tmp/evidently/bin/python benchmarks/evidently_baseline.py /tmp/samples

Evidently chooses the method itself from the size and the type of a column:
hypothesis tests at 0.05 up to 1,000 rows, distances at 0.1 above that.
"""

from __future__ import annotations

import os
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("DO_NOT_TRACK", "1")

import evidently
import pandas as pd
from evidently import DataDefinition, Dataset, Report
from evidently.metrics import ValueDrift

NUMERIC = ["age", "income", "tenure_months", "monthly_charges", "usage_gb", "support_calls"]
CATEGORICAL = ["region", "plan", "channel", "autopay", "churned"]


def judge(path: Path) -> list[dict[str, object]]:
    kind, rows, seed, _ = path.stem.split("__")
    current, reference = pd.read_parquet(path), pd.read_parquet(path.with_name(path.name.replace("current", "reference")))
    for column in CATEGORICAL:
        current[column], reference[column] = current[column].astype(str), reference[column].astype(str)
    schema = DataDefinition(numerical_columns=NUMERIC, categorical_columns=CATEGORICAL)
    report = Report([ValueDrift(column=c) for c in [*NUMERIC, *CATEGORICAL]])
    result = report.run(Dataset.from_pandas(current, schema), Dataset.from_pandas(reference, schema)).dict()
    out = []
    for metric in result["metrics"]:
        settings, value = metric["config"], float(metric["value"])
        is_test = "p_value" in settings["method"]
        out.append(
            {
                "kind": kind.replace("=", ":"), "rows": int(rows), "seed": int(seed), "unit": settings["column"],
                "method": settings["method"],
                "flagged": value < settings["threshold"] if is_test else value >= settings["threshold"],
                "score": 1 - value if is_test else value,
            }
        )  # fmt: skip
    return out


def main(folder: str, output: str = str(Path(__file__).parent / "results")) -> None:
    files = sorted(Path(folder).glob("*__current.parquet"))
    with ProcessPoolExecutor(os.cpu_count()) as pool:
        records = [r for batch in pool.map(judge, files, chunksize=8) for r in batch]
    frame = pd.DataFrame(records)
    frame.insert(0, "version", evidently.__version__)
    frame.to_csv(Path(output) / "evidently_decisions.csv.gz", index=False, float_format="%.6g")
    print(f"{len(files)} samples judged by Evidently {evidently.__version__}")


if __name__ == "__main__":
    main(*sys.argv[1:])
