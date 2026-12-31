"""How well the label check finds wrong labels, on public datasets it was not tuned on.

    python -m benchmarks.labels            # downloads about 5 MB once, 20 minutes on two cores
    python -m benchmarks.labels --quick    # four datasets

Labels are damaged in ways that happen: two rows exchange their labels (a join or
a sort that slipped), or a label turns into the one that it is easiest to confuse
with. Then the check that ships with the engine looks for them, without any hint.

The settings of the check were chosen on 17 other datasets, listed in
docs/LABEL_CHECK.md, and frozen before these were scored for the first time.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from datasentinel_engine.ingestion import Table, ingest_file
from datasentinel_engine.labels import LABEL_CHECK_VERSION, check_labels
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import cross_val_predict

from benchmarks.environment import RESULTS, describe

CACHE = Path(os.environ.get("DS_BENCHMARK_CACHE", Path.home() / ".cache" / "datasentinel-benchmarks"))
PMLB = "https://media.githubusercontent.com/media/EpistasisLab/pmlb/master/datasets/{0}/{0}.tsv.gz"
RAW = "https://raw.githubusercontent.com/"
TEXTS = {
    "bbc_news": RAW + "mdsohaib/BBC-News-Classification/master/bbc-text.csv",
    "banking77": RAW + "PolyAI-LDN/task-specific-datasets/master/banking_data/train.csv",
    "sst2": RAW + "clairett/pytorch-sentiment-classification/master/data/SST2/train.tsv",
}
#: SHA-256 of what was downloaded for the published numbers.
HASHES: dict[str, str] = json.loads((Path(__file__).parent / "labels_sources.json").read_text())
QUICK = ("car_evaluation", "dermatology", "heart_disease_cleveland", "bbc_news")
ROWS = 2_000
#: name, share of labels that are damaged
DAMAGE: tuple[tuple[str, float], ...] = (("none", 0.0), ("swapped", 0.05), ("swapped", 0.02), ("confusable", 0.05))
Record = dict[str, Any]


def download(name: str) -> bytes:
    path = CACHE / f"labels-{name}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(TEXTS.get(name) or PMLB.format(name), timeout=60) as answer:
            path.write_bytes(answer.read())
    data = path.read_bytes()
    found = hashlib.sha256(data).hexdigest()
    if found != HASHES[name]:
        raise SystemExit(
            f"{path} has SHA-256 {found}, expected {HASHES[name]}. The publisher changed it, or delete it and try again."
        )
    return data


def load(name: str) -> pd.DataFrame:
    """At most 2,000 rows with the label in a column called ``target``."""
    data = download(name)
    if name == "sst2":
        lines = [line.rsplit("\t", 1) for line in data.decode().splitlines()]
        frame = pd.DataFrame(lines, columns=["text", "target"])
    elif name in TEXTS:
        frame = pd.read_csv(io.BytesIO(data)).rename(columns={"category": "target"})
    else:
        frame = pd.read_csv(io.BytesIO(gzip.decompress(data)), sep="\t")
    frame = frame.sample(min(len(frame), ROWS), random_state=0)
    sizes = frame["target"].value_counts()
    frame = frame[frame["target"].isin(sizes[sizes >= 10].index)].reset_index(drop=True)
    return frame.assign(target="c" + frame["target"].astype(str))


def confusable(frame: pd.DataFrame, names: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """The label that each row would most easily be mistaken for."""
    if "text" in frame:
        from sklearn.feature_extraction.text import TfidfVectorizer

        columns: Any = TfidfVectorizer(min_df=2, sublinear_tf=True).fit_transform(frame["text"])
    else:
        columns = frame.drop(columns="target").to_numpy(float)
        columns = np.nan_to_num(columns, nan=-9999)
    # Another model with another seed than the check uses.
    chance = cross_val_predict(
        ExtraTreesClassifier(100, random_state=7, n_jobs=-1), columns, labels, cv=5, method="predict_proba"
    )
    chance[np.arange(len(labels)), labels] = -1
    return names[chance.argmax(axis=1)]


def damage(frame: pd.DataFrame, kind: str, share: float) -> tuple[pd.DataFrame, np.ndarray]:
    rng = np.random.default_rng(100)
    given = frame["target"].to_numpy(str)
    changed, count = given.copy(), max(2, round(share * len(given)))
    if kind == "swapped":
        queue, done = rng.permutation(len(given)).tolist(), 0
        while done < count and len(queue) > 1:
            a = queue.pop()
            b = next((x for x in reversed(queue) if given[x] != given[a]), None)
            if b is None:
                break
            queue.remove(b)
            changed[a], changed[b], done = given[b], given[a], done + 2
    elif kind == "confusable":
        names, labels = np.unique(given, return_inverse=True)
        rows = rng.choice(len(given), count, replace=False)
        changed[rows] = confusable(frame, names, labels)[rows]
    return frame.assign(target=changed), changed != given


def score(name: str, frame: pd.DataFrame, kind: str, share: float) -> Record:
    data, wrong = damage(frame, kind, share)
    with tempfile.TemporaryDirectory() as folder:
        source, stored = Path(folder) / "data.csv", Path(folder) / "stored"
        data.to_csv(source, index=False)
        ingested = ingest_file(source, "data.csv", stored)
        started = time.perf_counter()
        result = check_labels(Table(stored, ingested.columns), "target")
        seconds = time.perf_counter() - started
    if result is None or result.status != "checked" or result.self_test is None:
        raise RuntimeError(f"{name}: {result}")
    # The list is complete here: it holds 1,000 rows and nothing comes close.
    named = {x.row - 1: x.suggested for x in result.listed}
    hits = [row for row in named if wrong[row]]
    truth = frame["target"].to_numpy(str)
    return {
        "dataset": name, "damage": kind, "share": share, "rows": len(frame), "classes": result.classes,
        "text": name in TEXTS, "reliability": result.reliability, "self_test_precision": result.self_test.precision,
        "agreement": result.agreement, "wrong": int(wrong.sum()), "named": len(named), "right": len(hits),
        "suggestion_right": sum(named[row] == truth[row] for row in hits),
        "expected_right": round(sum(x.probability for x in result.listed), 2), "seconds": round(seconds, 1),
    }  # fmt: skip


def total(records: list[Record]) -> Record:
    summed = {key: sum(r[key] for r in records) for key in ("rows", "wrong", "named", "right", "suggestion_right")}
    share = lambda part, whole: round(part / whole, 4) if whole else None  # noqa: E731
    return {
        "datasets": len({r["dataset"] for r in records}), **summed,
        "precision": share(summed["right"], summed["named"]), "recall": share(summed["right"], summed["wrong"]),
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--output", type=Path, default=RESULTS)
    options = parser.parse_args()
    records: list[Record] = []
    for name in QUICK if options.quick else HASHES:
        frame = load(name)
        for kind, share in DAMAGE:
            records.append(score(name, frame, kind, share))
            print(json.dumps(records[-1]), flush=True)
    summary = {
        level: {
            f"{kind} {share:.0%}" if share else "undamaged": total(chosen)
            for kind, share in DAMAGE
            if (chosen := [r for r in records if (r["reliability"], r["damage"], r["share"]) == (level, kind, share)])
        }
        for level in ("reliable", "hint", "none")
    }
    options.output.mkdir(parents=True, exist_ok=True)
    report = {
        "label_check_version": LABEL_CHECK_VERSION,
        "environment": describe(),
        "summary": summary,
        "records": records,
    }
    (options.output / "labels.json").write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
