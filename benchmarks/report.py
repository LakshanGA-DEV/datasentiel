"""Turn the result files into summary tables, charts and Markdown.

    python -m benchmarks.report

Reads only ``benchmarks/results``. Every number in docs/BENCHMARK_RESULTS.md and
docs/PERFORMANCE_REPORT.md is written here, none is typed by hand.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import average_precision_score, roc_auc_score

from benchmarks.config import CATEGORICAL, NUMERIC
from benchmarks.environment import RESULTS

DOCS = ROOT / "docs"
IMAGES = DOCS / "images" / "benchmarks"
DETECTION_COLUMNS = [*NUMERIC, *CATEGORICAL]
EVIDENTLY_VERSION = "0.7.23"
#: The same files, judged by the engine of release 1.0.
BEFORE = RESULTS / "release-1.0"

DETECTORS = ["datasentinel", "unadjusted tests", "PSI only", "evidently"]
LABELS = {
    "datasentinel": "DataSentinel", "unadjusted tests": "One test per column, p < 0.05",
    "PSI only": "PSI ≥ 0.10", "evidently": "Evidently defaults",
}  # fmt: skip
SHIFTS = ["numeric_shift", "numeric_spread", "categorical_shift", "unseen_category", "class_imbalance"]
KINDS = [
    "missing_spike", "duplicate_rows", "numeric_shift", "numeric_spread", "categorical_shift",
    "unseen_category", "schema_change", "class_imbalance", "invalid_values", "broken_relation", "leaked_label",
]  # fmt: skip
#: Faults that release 1.0 did not look for.
NEW = ["broken_relation", "leaked_label"]
NAMES = {
    "missing_spike": "Missing-value spike", "duplicate_rows": "Duplicate records", "numeric_shift": "Numeric shift",
    "numeric_spread": "Numeric spread", "categorical_shift": "Categorical shift", "unseen_category": "Unseen category",
    "schema_change": "Schema change", "class_imbalance": "Class imbalance", "invalid_values": "Invalid values",
    "broken_relation": "Broken relation", "leaked_label": "Leaked label",
    "multiple": "Three faults at once", "clean": "No fault",
}  # fmt: skip


def wilson(hits: int, total: int) -> tuple[float, float]:
    if total == 0:
        return float("nan"), float("nan")
    interval = stats.binomtest(int(hits), int(total)).proportion_ci(method="wilson")
    return float(interval.low), float(interval.high)


def f1(tp: float, fp: float, fn: float) -> float:
    return 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else float("nan")


def score(rows: pd.DataFrame) -> dict[str, Any]:
    """Counts, rates and 95% intervals. F1 is resampled by dataset, because the
    columns of one dataset are not independent observations."""
    actual, flagged = rows["actual"].to_numpy(bool), rows["flagged"].to_numpy(bool)
    tp, fp = int((actual & flagged).sum()), int((~actual & flagged).sum())
    fn, tn = int((actual & ~flagged).sum()), int((~actual & ~flagged).sum())
    per = (
        pd.DataFrame({"g": rows["kind"] + rows["seed"].astype(str), "tp": actual & flagged, "fp": ~actual & flagged, "fn": actual & ~flagged})
        .groupby("g").sum().to_numpy()
    )  # fmt: skip
    faulty = per[(per[:, 0] + per[:, 2]) > 0]
    clean = per[(per[:, 0] + per[:, 2]) == 0]
    rng = np.random.default_rng(1)
    draws = []
    for _ in range(2_000):
        t = sum(part[rng.integers(0, len(part), len(part))].sum(axis=0) for part in (faulty, clean) if len(part))
        draws.append(f1(*t))
    out: dict[str, Any] = {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else float("nan"),
        "recall": tp / (tp + fn) if tp + fn else float("nan"),
        "f1": f1(tp, fp, fn),
        "fpr": fp / (fp + tn) if fp + tn else float("nan"),
        "precision_ci": wilson(tp, tp + fp), "recall_ci": wilson(tp, tp + fn), "fpr_ci": wilson(fp, fp + tn),
        "f1_ci": tuple(float(v) for v in np.nanpercentile(draws, [2.5, 97.5])),
    }  # fmt: skip
    values = pd.to_numeric(rows["score"], errors="coerce")
    if values.notna().all() and actual.any() and not actual.all():
        out["roc_auc"] = float(roc_auc_score(actual, values))
        out["pr_auc"] = float(average_precision_score(actual, values))
    return out


def overall(decisions: pd.DataFrame, kinds: list[str]) -> dict[str, float]:
    """All judgements of DataSentinel in one count, built like ``by_fault``."""
    ours = decisions[decisions.detector == "datasentinel"]
    total = np.zeros(4)
    for _, block in ours.groupby("rows"):
        for kind in kinds:
            part = block[(block.fault == ("distribution" if kind in SHIFTS else kind)) & block.kind.isin([kind, "clean"])]
            part = part[(part.kind == kind) | part.seed.isin(part.loc[part.kind == kind, "seed"].unique())]
            a, f = part.actual.to_numpy(bool), part.flagged.to_numpy(bool)
            total += [(a & f).sum(), (~a & f).sum(), (a & ~f).sum(), (~a & ~f).sum()]
    tp, fp, fn, tn = total
    return {"judgements": total.sum(), "precision": tp / (tp + fp), "recall": tp / (tp + fn), "f1": f1(tp, fp, fn), "fpr": fp / (fp + tn)}


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    decisions = pd.read_csv(RESULTS / "detection_decisions.csv.gz")
    other = RESULTS / "evidently_decisions.csv.gz"
    if other.exists():
        evidently = pd.read_csv(other)
        truth = decisions[(decisions.detector == "datasentinel") & (decisions.fault == "distribution")]
        truth = truth[["kind", "rows", "seed", "unit", "actual"]]
        evidently = evidently.merge(truth, on=["kind", "rows", "seed", "unit"], validate="one_to_one")
        evidently["detector"], evidently["fault"] = "evidently", "distribution"
        decisions = pd.concat([decisions, evidently[decisions.columns]], ignore_index=True)
    return decisions, pd.read_csv(RESULTS / "detection_samples.csv")


def by_fault(decisions: pd.DataFrame) -> pd.DataFrame:
    """Each fault kind against the clean datasets. To keep the classes
    comparable, as many clean datasets as faulty ones are used."""
    table = []
    for rows, block in decisions.groupby("rows"):
        for kind in KINDS:
            fault = "distribution" if kind in SHIFTS else kind
            part = block[(block.fault == fault) & block.kind.isin([kind, "clean"])]
            seeds = part.loc[part.kind == kind, "seed"].unique()
            part = part[(part.kind == kind) | part.seed.isin(seeds)]
            for detector in DETECTORS:
                chosen = part[part.detector == detector]
                if len(chosen):
                    table.append({"rows": rows, "fault": kind, "detector": detector, **score(chosen)})
    return pd.DataFrame(table)


def clean_alarms(decisions: pd.DataFrame) -> pd.DataFrame:
    clean = decisions[(decisions.kind == "clean") & (decisions.fault == "distribution")]
    table = []
    for (rows, detector), block in clean.groupby(["rows", "detector"]):
        any_flag = block.groupby("seed").flagged.any()
        table.append(
            {"rows": rows, "detector": detector, "datasets": len(any_flag), "alarmed": int(any_flag.sum()),
             "rate": any_flag.mean(), "ci": wilson(any_flag.sum(), len(any_flag))}
        )  # fmt: skip
    return pd.DataFrame(table)


def sensitivity(decisions: pd.DataFrame) -> pd.DataFrame:
    part = decisions[decisions.kind.str.startswith("shift:") & decisions.actual].copy()
    part["shift"] = part.kind.str.slice(6).astype(float)
    out = part.groupby(["rows", "detector", "shift"]).flagged.agg(hits="sum", total="count").reset_index()
    out["rate"] = out.hits / out.total
    return out


# ------------------------------------------------------------------ charts

INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
COLOURS = {"datasentinel": "#257de0", "unadjusted tests": "#f47230", "PSI only": "#00b894", "evidently": "#f2a600"}
STAGE_NAMES = {"ingest": "Ingestion", "profile": "Profile", "validate": "Contract", "drift": "Drift", "anomalies": "Anomalies", "gate": "Gate"}


def _figure(panels: int, height: float = 3.6) -> tuple[Any, list[Any]]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "svg.fonttype": "path", "svg.hashsalt": "datasentinel",
        "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": GRID,
    })  # fmt: skip
    figure, axes = plt.subplots(1, panels, figsize=(9.6, height), layout="constrained", squeeze=False)
    for axis in axes[0]:
        axis.spines[["top", "right", "left"]].set_visible(False)
        axis.grid(axis="y", color=GRID, linewidth=0.8)
        axis.set_axisbelow(True)
        axis.tick_params(length=0)
    return figure, list(axes[0])


def _save(figure: Any, name: str) -> None:
    IMAGES.mkdir(parents=True, exist_ok=True)
    figure.savefig(IMAGES / f"{name}.svg", facecolor="white", metadata={"Date": None})


def chart_sensitivity(curve: pd.DataFrame) -> None:
    figure, axes = _figure(2)
    for axis, (rows, block) in zip(axes, curve.groupby("rows"), strict=True):
        for detector in DETECTORS:
            line = block[block.detector == detector].sort_values("shift")
            axis.plot(line["shift"], line.rate, color=COLOURS[detector], linewidth=2, marker="o", markersize=6,
                      markeredgecolor="white", markeredgewidth=1.2, label=LABELS[detector],
                      linestyle=(0, (3, 3)) if detector == "evidently" else "-", zorder=3 if detector == "evidently" else 2)  # fmt: skip
        axis.set_title(f"{rows:,} rows", loc="left", color=INK, fontsize=11)
        axis.set_xlabel("Shift of the mean, in standard deviations")
        axis.set_ylim(-0.03, 1.05)
        axis.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    axes[0].set_ylabel("Datasets flagged")
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(handles, labels, loc="outside lower center", ncols=4, frameon=False)
    _save(figure, "sensitivity")


def chart_false_alarms(alarms: pd.DataFrame) -> None:
    figure, axes = _figure(2, 2.6)
    for axis, (rows, block) in zip(axes, alarms.groupby("rows"), strict=True):
        block = block.set_index("detector").loc[DETECTORS[::-1]]
        axis.barh([LABELS[d] for d in block.index], block.rate, height=0.45, color=[COLOURS[d] for d in block.index])
        for y, rate in enumerate(block.rate):
            axis.text(max(rate, 0) + 0.015, y, f"{rate:.1%}", va="center", color=INK)
        axis.set_xlim(0, 1)
        axis.grid(axis="y", visible=False)
        axis.grid(axis="x", color=GRID, linewidth=0.8)
        axis.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        axis.set_title(f"{rows:,} rows", loc="left", color=INK, fontsize=11)
    axes[1].set_yticklabels([])
    _save(figure, "false-alarms")


def chart_scaling(runs: pd.DataFrame) -> None:
    part = runs[runs.series == "rows"]
    figure, axes = _figure(2, 3.8)
    colours = dict(zip(STAGE_NAMES, ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"], strict=True))
    for stage in ("ingest", "profile", "validate", "drift", "anomalies"):
        line = part[part.stage == stage].groupby("rows").seconds.median()
        axes[0].plot(line.index, line, color=colours[stage], linewidth=2, marker="o", markersize=6,
                     markeredgecolor="white", markeredgewidth=1.2, label=STAGE_NAMES[stage])  # fmt: skip
    axes[0].set(xscale="log", yscale="log", xlabel="Rows (log scale)", ylabel="Seconds (log scale)")
    axes[0].set_title("Time per stage", loc="left", color=INK, fontsize=11)
    axes[0].legend(frameon=False, fontsize=9)
    memory = part.groupby(["rows", "repeat"]).peak_mb.max().groupby("rows").median()
    axes[1].plot(memory.index, memory, color="#257de0", linewidth=2, marker="o", markersize=6, markeredgecolor="white", markeredgewidth=1.2)
    axes[1].annotate(f"{memory.iloc[-1]:,.0f} MB", (memory.index[-1], memory.iloc[-1]), xytext=(-8, 6),
                     textcoords="offset points", ha="right", color=INK)  # fmt: skip
    axes[1].set(xscale="log", xlabel="Rows (log scale)", ylabel="MB", ylim=(0, memory.max() * 1.15))
    axes[1].set_title("Peak memory of the whole analysis", loc="left", color=INK, fontsize=11)
    for axis in axes:
        axis.xaxis.set_major_formatter(lambda v, _: f"{v / 1e6:g}M" if v >= 1e6 else f"{v / 1e3:g}K")
    _save(figure, "scaling")


# ---------------------------------------------------------------- Markdown


def table(header: list[str], rows: list[list[Any]], left: int = 1) -> str:
    align = [":--" if i < left else "--:" for i in range(len(header))]
    return "\n".join("| " + " | ".join(str(c) for c in row) + " |" for row in [header, align, *rows]) + "\n"


def pct(value: float, digits: int = 1) -> str:
    return "–" if pd.isna(value) else f"{value:.{digits}%}"


def span(interval: tuple[float, float], digits: int = 0) -> str:
    return f"{interval[0] * 100:.{digits}f}–{interval[1] * 100:.{digits}f}"


def environment_table(meta: dict[str, Any]) -> str:
    e = meta["environment"]
    rows = [
        ["Processor", f"{e['cpu']}, {e['cores']} cores"], ["Memory", f"{e['memory_gb']} GB"], ["System", e["system"]],
        ["Python", e["python"]], ["Packages", ", ".join(f"{k} {v}" for k, v in e["packages"].items())],
        ["Engine revision", f"`{e['engine_commit']}`"],
    ]  # fmt: skip
    return table(["", ""], rows, left=2)


def write_detection(
    decisions_: pd.DataFrame, faults: pd.DataFrame, alarms: pd.DataFrame, curve: pd.DataFrame, samples: pd.DataFrame
) -> None:
    meta = json.loads((RESULTS / "detection_run.json").read_text())
    config = meta["config"]
    small, large = config["rows"]
    raw = pd.read_csv(RESULTS / "evidently_decisions.csv.gz")
    chi = raw[(raw.kind == "clean") & (raw["rows"] == small)].groupby("unit").flagged.mean()
    speed = samples.groupby(["kind", "rows"]).seconds.median()
    small_runs = json.loads((RESULTS / "small_samples.json").read_text())
    ours = faults[faults.detector == "datasentinel"].set_index(["rows", "fault"])
    alarm = alarms.set_index(["rows", "detector"]).rate

    def rate(rows: int, detector: str, shift: float) -> float:
        hit = curve[(curve["rows"] == rows) & (curve.detector == detector) & np.isclose(curve["shift"], shift)]
        return float(hit.rate.iloc[0])

    main_rows = []
    for kind in KINDS:
        for rows in (small, large):
            r = ours.loc[(rows, kind)]
            main_rows.append([
                NAMES[kind] if rows == small else "", f"{rows:,}", r.tp, r.fp, r.fn, r.tn, pct(r.precision), pct(r.recall),
                span(r.recall_ci), f"{r.f1:.3f}", f"{r.f1_ci[0]:.3f}–{r.f1_ci[1]:.3f}", pct(r.fpr, 2),
            ])  # fmt: skip

    compare = []
    for kind in SHIFTS:
        for rows in (small, large):
            cells: list[Any] = [NAMES[kind] if rows == small else "", f"{rows:,}"]
            for detector in DETECTORS:
                r = faults[(faults["rows"] == rows) & (faults.fault == kind) & (faults.detector == detector)].iloc[0]
                cells.append(f"{pct(r.recall, 0)} / {pct(r.precision, 0)} / {r.f1:.2f}")
            compare.append(cells)

    areas = []
    for kind in SHIFTS:
        for rows in (small, large):
            cells = [NAMES[kind] if rows == small else "", f"{rows:,}"]
            for detector in DETECTORS:
                r = faults[(faults["rows"] == rows) & (faults.fault == kind) & (faults.detector == detector)].iloc[0]
                cells.append(f"{r.roc_auc:.3f} / {r.pr_auc:.3f}")
            areas.append(cells)

    clean = [
        [LABELS[d], *(f"{pct(b.rate)} ({span(b.ci)})" for b in (alarms[(alarms["rows"] == n) & (alarms.detector == d)].iloc[0] for n in (small, large)))]
        for d in DETECTORS
    ]
    decisions = []
    shares = samples.groupby(["rows", "kind"]).status.value_counts(normalize=True).unstack().fillna(0)
    for kind in ["clean", *KINDS, "multiple"]:
        decisions.append([NAMES[kind], *(pct(shares.loc[(n, kind)].get(s, 0), 0) for n in (small, large) for s in ("PASS", "WARNING", "BLOCK"))])

    anomaly = []
    cells_ = samples[samples.kind == "invalid_values"]
    for column in ("age", "income", "support_calls", "monthly_charges"):
        for rows in (small, large):
            c = cells_[(cells_["rows"] == rows) & (cells_.column == column)][["row_tp", "row_fp", "row_fn"]].sum()
            value = {"age": "-1", "income": "-999", "monthly_charges": "99999", "support_calls": "-5"}[column]
            anomaly.append([f"`{column}` = {value}" if rows == small else "", f"{rows:,}", f"{int(c.row_tp + c.row_fn):,}",
                            pct(c.row_tp / (c.row_tp + c.row_fn)), pct(c.row_tp / (c.row_tp + c.row_fp))])  # fmt: skip
    quiet_rate = rows_flagged(samples)[1]

    before = pd.read_csv(BEFORE / "detection_decisions.csv.gz")
    before_samples = pd.read_csv(BEFORE / "detection_samples.csv")
    shared = [k for k in KINDS if k not in NEW]
    old_total, new_total = overall(before, shared), overall(decisions_, shared)
    old_all, new_all = overall(before, KINDS), overall(decisions_, KINDS)
    old_rows, new_rows = rows_flagged(before_samples), rows_flagged(samples)
    old_faults = by_fault(before)
    old_faults = old_faults[old_faults.detector == "datasentinel"].set_index(["rows", "fault"])
    missed = [(NAMES[k], n, ours.loc[(n, k)].recall) for k in KINDS for n in (small, large) if ours.loc[(n, k)].recall < 1]
    missed_text = ", ".join(f"{name.lower()} {pct(r, 0)}" for name, _, r in missed)
    assert all(n == small for _, n, _ in missed), "rewrite the summary: something was missed in the larger datasets, too"
    relations = decisions_[(decisions_.kind == "clean") & (decisions_.fault == "broken_relation")].groupby("rows").flagged.mean()
    real = pd.read_csv(RESULTS / "real_data.csv")
    real_clean = real[real.kind == "clean"]
    real_wrong = int(((real_clean.wrong_columns > 0) | (real_clean.wrong_pairs > 0)).sum())
    real_faults = real[real.kind != "clean"]

    text = f"""# Benchmark results

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

{meta["samples"]:,} synthetic datasets went through the complete pipeline: CSV file, ingestion, profile, a contract drafted
from the reference, drift, anomalies and the gate with its default policy. How the faults are made and how the
numbers are computed is described in [BENCHMARK_METHODOLOGY.md](BENCHMARK_METHODOLOGY.md).

Most of this page is about **synthetic data from one generator**, where the truth is known. [Six real datasets](#real-datasets) with
injected faults follow further down. Neither predicts accuracy on your data.

## In short

- **Everything found with {large:,} rows**, all eleven fault types in {config["seeds"]} of {config["seeds"]} datasets each. With {small:,} rows the exceptions are: {missed_text}.
- **Few false alarms.** Of {config["clean_seeds"]} clean datasets with {small:,} rows, {pct(alarm[(small, "datasentinel")])} raised a drift alarm for a column and {pct(relations[small])} one for a relation; with
  {large:,} rows none did. Testing every column at p < 0.05 raised one on {pct(alarm[(small, "unadjusted tests")], 0)} and {pct(alarm[(large, "unadjusted tests")], 0)}.
- **Better than release 1.0** on the same files: recall {pct(old_total["recall"])} → {pct(new_total["recall"])}, F1 {old_total["f1"]:.3f} → {new_total["f1"]:.3f} for the faults that both look for. With the two new
  kinds of faults, F1 went from {old_all["f1"]:.3f} to {new_all["f1"]:.3f}.
- **Placeholders are found row by row:** {pct(new_rows[0][small], 0)} of them (1.0: {pct(old_rows[0][small], 0)}), while the share of ordinary rows called unusual fell from {pct(old_rows[1][large], 2)} to {pct(new_rows[1][large], 2)}.
- **Real data:** {pct(real_faults.found.astype(bool).mean(), 0)} of {len(real_faults):,} injected faults found, {real_wrong} false alarm{"" if real_wrong == 1 else "s"} in {len(real_clean)} comparisons without a fault.

{comparison(decisions_, faults, alarms, samples)}
## Detection by fault type

DataSentinel only. Each row compares {config["seeds"]} faulty datasets with {config["seeds"]} clean ones. Drift, missing values and invalid values are
judged per column, so a wrong column counts as a false positive. The intervals are 95%.

{table(["Fault", "Rows", "TP", "FP", "FN", "TN", "Precision", "Recall (TPR)", "Recall, 95% interval, %", "F1", "F1, 95% interval", "FPR"], main_rows)}
An upper or lower limit at 100% or 0% still has room for error: 100 hits in 100 trials is compatible with a true
rate of 96%.

## False alarms on clean data

Share of clean datasets where at least one of {len(DETECTION_COLUMNS)} columns was reported as drifted. In brackets: 95% interval, %.

{table(["Detector", f"{small:,} rows", f"{large:,} rows"], clean)}
Smaller datasets are noisier. Clean data again, {small_runs[0]["datasets"]} datasets per size:

{table(["Rows", "Drift alarm", "Gate did not say PASS"], [[r["rows"], pct(r["drift_alarms"] / r["datasets"]), pct(r["not_passed"] / r["datasets"])] for r in small_runs])}
![Share of clean datasets with a false drift alarm](images/benchmarks/false-alarms.svg)

Evidently {EVIDENTLY_VERSION} uses hypothesis tests up to 1,000 rows and distances above. Its chi-square test treats the reference
as exact and ignores that the reference is a sample too. With two samples of equal size this rejects about 31% of
unchanged columns with five categories and 22% with three. Measured here: {pct(chi["region"], 0)} for `region` (five) and {pct(chi["plan"], 0)} for `plan` (three). At {large:,}
rows it raised no false alarm.

## Comparison on distribution changes

Recall / precision / F1. All detectors judge the same columns of the same datasets.

{table(["Fault", "Rows", *(LABELS[d] for d in DETECTORS)], compare, left=1)}
With {large:,} rows DataSentinel finds every one of these changes without a false alarm. Evidently's defaults miss some of the weaker categorical ones there, and
PSI alone misses more. With {small:,} rows PSI alone is slightly more precise on numeric columns, because DataSentinel raises a few chance alarms; in exchange PSI
overlooks a fifth of the weak categorical changes and notices small shifts later (next figure). All detectors run with their defaults, and all of them can be tuned.

## How small a change is noticed

`income` is moved by a known amount, {config["shift_seeds"]} datasets per point.

![Share of datasets flagged for each size of shift](images/benchmarks/sensitivity.svg)

{table(["Shift (SD)", *(f"{LABELS[d]}, {n:,}" for n in (small, large) for d in DETECTORS)], [[f"{s:g}", *(pct(rate(n, d, s), 0) for n in (small, large) for d in DETECTORS)] for s in config["shifts"]])}
At {large:,} rows DataSentinel and Evidently behave almost alike: both then decide by the same Wasserstein threshold of 0.1.

With {large:,} rows a test alone flags a shift of 0.05 standard deviations {pct(rate(large, "unadjusted tests", 0.05), 0)} of the time. DataSentinel flags it {pct(rate(large, "datasentinel", 0.05), 0)} of
the time: such a change is real but usually too small to matter. This is a design decision. Users who need to see tiny
shifts must lower the effect thresholds.

## Decisions of the quality gate

Default policy, contract drafted from the reference.

{table(["Data", *(f"{s}, {n:,}" for n in (small, large) for s in ("PASS", "WARNING", "BLOCK"))], decisions)}
Duplicated records block because the drafted contract demands unique customer ids.

## Impossible values, row by row

Which rows with an impossible value did anomaly detection flag, without help from the contract?

{table(["Injected value", "Rows", "Bad rows", "Found (recall)", "Precision"], anomaly)}
On clean data {pct(quiet_rate[small], 2)} of the rows are called unusual with {small:,} rows and {pct(quiet_rate[large], 2)} with {large:,}. They are the natural tails of
skewed columns, and they are most of the other rows flagged here. The four injected values are typical fillers or lone negatives at the edge of a column. Wrong values that look
like all others are not found this way.

{real_section()}
## Time to a decision

Median seconds from the CSV file to the finished decision, reference already loaded. Two datasets were processed at the same time on two
cores, together with other work, so these are upper estimates. Clean measurements are in the
[performance report](PERFORMANCE_REPORT.md).

{table(["Data", f"{small:,} rows", f"{large:,} rows"], [[NAMES[k], f"{speed[(k, small)]:.2f} s", f"{speed[(k, large)]:.2f} s"] for k in ("clean", *KINDS, "multiple")])}
A fault is found in the first analysis of the file that contains it. There is no waiting for a window of data.

## Ranking quality

ROC-AUC / PR-AUC of the continuous drift score, independent of any threshold. The score of DataSentinel is the larger
of PSI and normalised Wasserstein distance; for the tests it is 1 − p.

{table(["Fault", "Rows", *(LABELS[d] for d in DETECTORS)], areas, left=1)}
At {small:,} rows the combined score ranks categorical changes worse than the other scores do. PSI of small samples is noisy, and
the noise floor that corrects the decision is not part of the score. The interface therefore shows the class and the
evidence, not a ranking by score alone.

## Limits of this benchmark

- One generator, thirteen columns, independent rows. No seasonality and no free text. The real datasets are wider and messier, but their faults are injected, too.
- Every faulty dataset has a clearly defined fault. Real incidents are messier.
- The size of the injected faults is a choice. Weaker faults give lower recall; the sensitivity curve shows how.
- Reference and current data have the same size.
- The contract is drafted from clean data of the same generator, which is favourable for the invalid-value results.
- The generator, the faults and the detector have the same author. Faults that did not come to my mind are not in here.

## Environment

{environment_table(meta)}
Seeds {meta["first_seed"]:,} and above. {meta["samples"]:,} datasets in {meta["wall_seconds"] / 60:.0f} minutes on both cores.

## Reproduce

```bash
python -m benchmarks.detection --keep-samples /tmp/samples
# Evidently needs an environment of its own, see benchmarks/evidently_baseline.py
/tmp/evidently/bin/python benchmarks/evidently_baseline.py /tmp/samples
python -m benchmarks.small_samples
python -m benchmarks.real_data

# release 1.0 on the same files
git worktree add /tmp/release-1.0 afbe644
export DS_BENCHMARK_ENGINE=/tmp/release-1.0/backend
python -m benchmarks.detection --no-shifts --output benchmarks/results/release-1.0
python -m benchmarks.real_data --output benchmarks/results/release-1.0

unset DS_BENCHMARK_ENGINE
python -m benchmarks.report
```

Raw data: [`detection_decisions.csv.gz`](../benchmarks/results/detection_decisions.csv.gz) (one row per judgement),
[`detection_samples.csv`](../benchmarks/results/detection_samples.csv) (one per dataset),
[`detection_summary.csv`](../benchmarks/results/detection_summary.csv) and
[`detection_summary.json`](../benchmarks/results/detection_summary.json), [`real_data.csv`](../benchmarks/results/real_data.csv) and, for release 1.0, the
folder [`release-1.0`](../benchmarks/results/release-1.0).
"""
    (DOCS / "BENCHMARK_RESULTS.md").write_text(text, encoding="utf-8")


def rows_flagged(samples: pd.DataFrame) -> tuple[dict[int, float], dict[int, float]]:
    """Share of placeholder rows found, and share of clean rows flagged, by number of rows."""
    bad = samples[samples.kind == "invalid_values"].groupby("rows")[["row_tp", "row_fn"]].sum()
    clean = samples[samples.kind == "clean"].groupby("rows")[["row_fp", "row_tn"]].sum()
    return (bad.row_tp / bad.sum(axis=1)).to_dict(), (clean.row_fp / clean.sum(axis=1)).to_dict()


def comparison(decisions: pd.DataFrame, faults: pd.DataFrame, alarms: pd.DataFrame, samples: pd.DataFrame) -> str:
    """Release 1.0 and this one on the same files."""
    old = pd.read_csv(BEFORE / "detection_decisions.csv.gz")
    old_samples = pd.read_csv(BEFORE / "detection_samples.csv")
    now, before = faults[faults.detector == "datasentinel"], by_fault(old)
    before = before[before.detector == "datasentinel"].set_index(["rows", "fault"])
    now = now.set_index(["rows", "fault"])
    sizes = sorted(decisions["rows"].unique())
    rows = []
    for kind in KINDS:
        cells = [NAMES[kind]]
        for n in sizes:
            a, b = before.loc[(n, kind)], now.loc[(n, kind)]
            was = "not checked" if kind in NEW else f"{pct(a.recall, 0)} / {a.f1:.3f}"
            cells += [was, f"{pct(b.recall, 0)} / {b.f1:.3f}"]
        rows.append(cells)
    shared = [k for k in KINDS if k not in NEW]
    versions = [("1.0", old, clean_alarms(old), old_samples), ("1.1", decisions, alarms, samples)]
    totals = []
    for name, d, a, s in versions:
        both, every = overall(d, shared), overall(d, KINDS)
        rate = a[a.detector == "datasentinel"].set_index("rows").rate
        found, wrong = rows_flagged(s)
        totals.append([
            name, pct(both["precision"]), pct(both["recall"]), f"{both['f1']:.3f}", f"{every['f1']:.3f}",
            " / ".join(pct(rate[n]) for n in sizes), " / ".join(pct(found[n]) for n in sizes),
            " / ".join(pct(wrong[n], 2) for n in sizes),
        ])  # fmt: skip
    both_sizes = " / ".join(f"{n:,}" for n in sizes)
    return f"""## Release 1.0 and 1.1 on the same files

Both engines judged identical files with their own defaults. Neither had seen these seeds.

{table(["Release", "Precision", "Recall", "F1", "F1 with the two new faults", f"Clean datasets with a drift alarm, {both_sizes} rows", "Placeholder rows found", "Clean rows called unusual"], totals)}
Precision, recall and F1 count every judgement on both sizes together. The first three leave out the two faults that 1.0 did not
look for; the fourth counts them as missed by 1.0.

Recall / F1 by fault:

{table(["Fault", *(f"{v}, {n:,} rows" for n in sizes for v in ("1.0", "1.1"))], rows)}"""


REAL_NAMES = {
    "missing_spike": "Missing-value spike", "duplicate_rows": "Duplicate records", "numeric_shift": "Numeric shift",
    "categorical_shift": "Categorical shift", "unseen_category": "Unseen category", "broken_relation": "Broken relation",
    "placeholder": "Placeholder written into a column", "unit_error": "Values in another unit",
}  # fmt: skip


def real_section() -> str:
    now, old = pd.read_csv(RESULTS / "real_data.csv"), pd.read_csv(BEFORE / "real_data.csv")
    meta = json.loads((RESULTS / "real_data.json").read_text())
    rows = []
    for kind, name in REAL_NAMES.items():
        a, b = old[old.kind == kind], now[now.kind == kind]
        if len(b):
            hits = int(b.found.astype(bool).sum())
            was = "not checked" if kind == "broken_relation" else pct(a.found.astype(bool).mean())
            rows.append([name, len(b), was, pct(hits / len(b)), span(wilson(hits, len(b)))])
    clean = []
    for name, info in meta["sources"].items():
        cells: list[Any] = [f"`{name}`", f"{info['rows']:,}", info["columns"]]
        for d in (old, now):
            c = d[(d.dataset == name) & (d.kind == "clean")]
            cells.append(f"{int(((c.wrong_columns > 0) | (c.wrong_pairs > 0)).sum())} of {len(c)}")
        for d in (old, now):
            c = d[(d.dataset == name) & (d.kind == "clean")]
            size = c["rows"].iloc[0]
            cells.append(pct(c.row_fp.mean() / size) if c.row_fp.notna().all() else "over 1,000 rows")
        clean.append(cells)
    wrong = [int(((d[d.kind == "clean"].wrong_columns > 0) | (d[d.kind == "clean"].wrong_pairs > 0)).sum()) for d in (old, now)]
    total = int((now.kind == "clean").sum())
    lost = now[(now.kind == "categorical_shift") & ~now.found.astype(bool)].dataset.value_counts()
    where = " and ".join(f"`{name}` ({count})" for name, count in lost.items())
    return f"""## Real datasets

Six public datasets, each split at random into a reference and a current part of up to {meta["rows"]:,} rows. The two parts differ only by chance, so
**every reported drift is a false alarm**. Then one fault was put into the current part. No contract was used. {meta["samples"]:,} comparisons for each release.

{table(["Fault", "Comparisons", "Found by 1.0", "Found by 1.1", "95% interval, %"], rows)}
The categorical shifts that 1.1 missed are all in {where}. There one value already holds most of the rows. Recoding more rows to it changes
few of them, sometimes fewer than the threshold of 5%.

Without a fault, release 1.0 raised a false alarm in {wrong[0]} of {total} comparisons and release 1.1 in {wrong[1]}:

{table(["Dataset", "Rows", "Columns", "False alarms, 1.0", "1.1", "Rows called unusual, 1.0", "1.1"], clean)}
Rows called unusual in real data are not necessarily errors of the detector: `adult`, for example, writes `?` for unknown values and 99999 for very
high gains, and both are now recognised as placeholders. Nobody has labelled these rows, so no precision is given.

Sources with their exact revision and a hash are in [`benchmarks/real_data.py`](../benchmarks/real_data.py). The files are downloaded when the benchmark runs
and are not part of this repository.
"""


def write_performance(runs: pd.DataFrame) -> None:
    meta = json.loads((RESULTS / "performance_run.json").read_text())
    latency = json.loads((RESULTS / "api_latency.json").read_text()) if (RESULTS / "api_latency.json").exists() else None
    by_rows = runs[runs.series == "rows"]
    median = by_rows.groupby(["rows", "stage"]).seconds.median().unstack()
    totals = by_rows.groupby(["rows", "repeat"]).seconds.sum().groupby("rows").agg(["median", "min", "max"])
    memory = by_rows.groupby(["rows", "repeat"]).peak_mb.max().groupby("rows").median()
    names = by_rows.drop_duplicates("rows").set_index("rows")["size"].fillna("").to_dict()
    files = by_rows.drop_duplicates("rows").set_index("rows")["file_mb"].to_dict()
    stages = list(STAGE_NAMES)

    head = [[names[n] or "–", f"{n:,}", f"{files[n]:g} MB", f"{totals.loc[n, 'median']:.2f} s",
             f"{totals.loc[n, 'min']:.2f}–{totals.loc[n, 'max']:.2f}", f"{n / totals.loc[n, 'median']:,.0f}", f"{memory[n]:,.0f} MB"]
            for n in totals.index]  # fmt: skip
    detail = [[f"{n:,}", *(f"{median.loc[n, s]:.3f}" for s in stages)] for n in median.index]
    large = median[median.index >= 50_000]
    slope = {s: float(np.polyfit(np.log(large.index), np.log(large[s]), 1)[0]) for s in stages if s != "gate"}
    wide = runs[runs.series == "columns"]
    wide_total = wide.groupby(["columns", "repeat"]).seconds.sum().groupby("columns").median()
    wide_memory = wide.groupby(["columns", "repeat"]).peak_mb.max().groupby("columns").median()
    biggest = totals.index.max()

    text = f"""# Performance report

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

Measured with `python -m benchmarks.performance` on a small two-core cloud machine. Each run is a fresh process, repeated
{meta["config"]["repeats"]} times. Every row counts in the profile, the contract, drift per column and anomalies. Relations between columns
use at most 50,000 rows and the check for label leakage 20,000, evenly spaced over the file.

## Analysis engine

A full analysis reads the CSV file, profiles it, checks a contract, compares it with a reference of the same size,
looks for anomalies and decides. 13 columns.

{table(["Size", "Rows", "File", "Time (median)", "Range, s", "Rows per second", "Peak memory"], head)}
Peak memory is that of the whole process. Python with its libraries takes {meta["idle_mb"]:.0f} MB before any data is loaded.

![Time per stage and peak memory by number of rows](images/benchmarks/scaling.svg)

Seconds per stage, median:

{table(["Rows", *(STAGE_NAMES[s] for s in stages)], detail)}
### Scaling

The exponent of time against rows, fitted from 50,000 rows upwards. 1.0 means twice the rows take twice the time.

{table(["Stage", "Exponent"], [[STAGE_NAMES[s], f"{v:.2f}"] for s, v in slope.items()])}
Columns are read one at a time, so memory grows with the rows of the widest stage and much less with the number of columns:

{table(["Columns (100,000 rows)", "Time (median)", "Peak memory"], [[c, f"{wide_total[c]:.2f} s", f"{wide_memory[c]:,.0f} MB"] for c in wide_total.index])}
"""
    if latency:
        text += f"""## Server

Requests one after another against one API process and one worker on the same machine.

{table(["Rows", "Upload, until stored", "Gate, until decided"], [[f"{j['rows']:,}", f"{j['upload_seconds']} s", f"{j['decision_seconds']} s"] for j in latency["journeys"]])}
Response times, {latency["requests_per_endpoint"]} requests each:

{table(["Request", "Median", "95th percentile", "Size"], [[e["endpoint"], f"{e['p50_ms']} ms", f"{e['p95_ms']} ms", f"{e['kb']} KB"] for e in latency["endpoints"]])}
Concurrent load was not measured.

"""
    speed = json.loads((RESULTS / "release_speed.json").read_text())
    seconds = pd.DataFrame(speed["runs"]).groupby("engine").seconds.median()
    text += f"""## Compared with release 1.0

{speed["rows"]:,} rows, both engines in turns on the same files, {len(speed["runs"]) // 2} runs each, median: {seconds["1.0.0"]:.1f} s for 1.0 and {seconds["1.1.0"]:.1f} s for 1.1, which is
{seconds["1.1.0"] / seconds["1.0.0"] - 1:.0%} more. The time goes into the new checks for relations, placeholders and label leakage. Single runs on this machine differ by up to
{pd.DataFrame(speed["runs"]).groupby("engine").seconds.agg(lambda v: v.max() / v.min() - 1).max():.0%}, so times measured on different days must not be compared.

## What this means in practice

- The default upload limit is 200 MB and 10 million rows. {biggest:,} rows with 13 columns ({files[biggest]:g} MB) took {totals.loc[biggest, "median"]:.0f} s and {memory[biggest] / 1024:.1f} GB here.
  Larger files were not measured.
- Plan about {memory[biggest] / 1024 + 0.5:.1f} GB for each worker and for each upload that is parsed at the same time (`DS_CONCURRENT_UPLOADS`, 2 by default).
- One worker runs one analysis at a time. Start more workers to run more in parallel; they never share a job.
- Isolation Forest is trained on a bounded sample of rows, as the method prescribes, and then scores every row.

## Environment

{environment_table(meta)}
## Reproduce

```bash
python -m benchmarks.performance
python -m benchmarks.release_speed /tmp/release-1.0/backend
DATASENTINEL_API_KEY=... python -m benchmarks.api_latency http://localhost:8000
python -m benchmarks.report
```

Raw data: [`performance_runs.csv`](../benchmarks/results/performance_runs.csv).
"""
    (DOCS / "PERFORMANCE_REPORT.md").write_text(text, encoding="utf-8")


def main() -> None:
    decisions, samples = load()
    faults, alarms, curve = by_fault(decisions), clean_alarms(decisions), sensitivity(decisions)
    flat = faults.copy()
    for name in ("precision", "recall", "fpr", "f1"):
        flat[f"{name}_low"], flat[f"{name}_high"] = zip(*flat.pop(f"{name}_ci"), strict=True)
    flat.round(5).to_csv(RESULTS / "detection_summary.csv", index=False)
    summary = {
        "by_fault": json.loads(flat.round(5).to_json(orient="records")),
        "clean_alarms": json.loads(alarms.round(5).to_json(orient="records")),
        "sensitivity": json.loads(curve.round(5).to_json(orient="records")),
    }
    (RESULTS / "detection_summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    chart_sensitivity(curve)
    chart_false_alarms(alarms)
    write_detection(decisions, faults, alarms, curve, samples)
    if (RESULTS / "performance_runs.csv").exists():
        runs = pd.read_csv(RESULTS / "performance_runs.csv")
        chart_scaling(runs)
        write_performance(runs)
    print("Wrote docs/BENCHMARK_RESULTS.md and docs/PERFORMANCE_REPORT.md")


if __name__ == "__main__":
    main()
