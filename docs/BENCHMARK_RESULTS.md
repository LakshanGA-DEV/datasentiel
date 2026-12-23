# Benchmark results

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

4,200 synthetic datasets went through the complete pipeline: CSV file, ingestion, profile, a contract drafted
from the reference, drift, anomalies and the gate with its default policy. How the faults are made and how the
numbers are computed is described in [BENCHMARK_METHODOLOGY.md](BENCHMARK_METHODOLOGY.md).

These are results on **synthetic data from one generator**. They show how the detectors behave when the truth is
known. They do not predict accuracy on your data.

## In short

- **Few false alarms.** Of 300 clean datasets with 1,000 rows, 0.7% raised a drift alarm, and
  0.0% with 10,000 rows. Testing every column at p < 0.05 raised one on 34% and 38%.
- **Everything found** in seven of the nine fault types at both sizes: missing values, duplicates, numeric shift, numeric spread,
  unseen categories, schema changes and impossible values that a contract covers.
- **Weak categorical changes are missed.** Recall is 73% to 88% for categorical shift and class imbalance. The PSI
  threshold of 0.10 decides these cases. Lower `psi_potential` when small changes in the mix matter to you.
- **Anomaly detection does not replace rules.** Placeholder values such as `-1` lie close to real values, and the
  statistical detectors found almost none of them. The contract found all of them.

## Detection by fault type

DataSentinel only. Each row compares 100 faulty datasets with 100 clean ones. Drift, missing values and invalid values are
judged per column, so a wrong column counts as a false positive. The intervals are 95%.

| Fault | Rows | TP | FP | FN | TN | Precision | Recall (TPR) | Recall, 95% interval, % | F1 | F1, 95% interval | FPR |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| Missing-value spike | 1,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Duplicate records | 1,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Numeric shift | 1,000 | 100 | 5 | 0 | 2095 | 95.2% | 100.0% | 96–100 | 0.976 | 0.957–0.995 | 0.24% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Numeric spread | 1,000 | 100 | 4 | 0 | 2096 | 96.2% | 100.0% | 96–100 | 0.980 | 0.962–0.995 | 0.19% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Categorical shift | 1,000 | 84 | 7 | 16 | 2093 | 92.3% | 84.0% | 76–90 | 0.880 | 0.830–0.926 | 0.33% |
|  | 10,000 | 73 | 0 | 27 | 2100 | 100.0% | 73.0% | 64–81 | 0.844 | 0.780–0.895 | 0.00% |
| Unseen category | 1,000 | 100 | 5 | 0 | 2095 | 95.2% | 100.0% | 96–100 | 0.976 | 0.957–0.995 | 0.24% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Schema change | 1,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Class imbalance | 1,000 | 80 | 4 | 20 | 2096 | 95.2% | 80.0% | 71–87 | 0.870 | 0.816–0.918 | 0.19% |
|  | 10,000 | 88 | 0 | 12 | 2100 | 100.0% | 88.0% | 80–93 | 0.936 | 0.901–0.969 | 0.00% |
| Invalid values | 1,000 | 100 | 0 | 0 | 700 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 700 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |

An upper or lower limit at 100% or 0% still has room for error: 100 hits in 100 trials is compatible with a true
rate of 96%.

## False alarms on clean data

Share of clean datasets where at least one of 11 columns was reported as drifted. In brackets: 95% interval, %.

| Detector | 1,000 rows | 10,000 rows |
| :-- | --: | --: |
| DataSentinel | 0.7% (0–2) | 0.0% (0–1) |
| One test per column, p < 0.05 | 34.3% (29–40) | 37.7% (32–43) |
| PSI ≥ 0.10 | 0.0% (0–1) | 0.0% (0–1) |
| Evidently defaults | 76.3% (71–81) | 0.0% (0–1) |

Smaller datasets are noisier. Clean data again, 200 datasets per size:

| Rows | Drift alarm | Gate did not say PASS |
| :-- | --: | --: |
| 100 | 4.5% | 7.5% |
| 200 | 2.5% | 2.5% |
| 300 | 3.5% | 5.5% |
| 500 | 2.0% | 2.5% |

![Share of clean datasets with a false drift alarm](images/benchmarks/false-alarms.svg)

Evidently 0.7.23 uses hypothesis tests up to 1,000 rows and distances above. Its chi-square test treats the reference
as exact and ignores that the reference is a sample too. With two samples of equal size this rejects about 31% of
unchanged columns with five categories and 22% with three. Measured here: 35% for `region` (five) and 22% for `plan` (three). At 10,000
rows it raised no false alarm.

## Comparison on distribution changes

Recall / precision / F1. All detectors judge the same columns of the same datasets.

| Fault | Rows | DataSentinel | One test per column, p < 0.05 | PSI ≥ 0.10 | Evidently defaults |
| :-- | --: | --: | --: | --: | --: |
| Numeric shift | 1,000 | 100% / 95% / 0.98 | 100% / 54% / 0.70 | 100% / 100% / 1.00 | 100% / 30% / 0.46 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 53% / 0.69 | 99% / 100% / 0.99 | 100% / 100% / 1.00 |
| Numeric spread | 1,000 | 100% / 96% / 0.98 | 100% / 53% / 0.69 | 100% / 100% / 1.00 | 100% / 28% / 0.44 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 53% / 0.70 | 100% / 100% / 1.00 | 100% / 100% / 1.00 |
| Categorical shift | 1,000 | 84% / 92% / 0.88 | 100% / 52% / 0.68 | 84% / 100% / 0.91 | 100% / 31% / 0.48 |
|  | 10,000 | 73% / 100% / 0.84 | 100% / 56% / 0.71 | 73% / 100% / 0.84 | 87% / 100% / 0.93 |
| Unseen category | 1,000 | 100% / 95% / 0.98 | 100% / 51% / 0.68 | 100% / 100% / 1.00 | 100% / 31% / 0.47 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 55% / 0.71 | 100% / 100% / 1.00 | 96% / 100% / 0.98 |
| Class imbalance | 1,000 | 80% / 95% / 0.87 | 100% / 52% / 0.68 | 81% / 100% / 0.90 | 100% / 28% / 0.44 |
|  | 10,000 | 88% / 100% / 0.94 | 100% / 52% / 0.68 | 88% / 100% / 0.94 | 91% / 100% / 0.95 |

Two things stand out. First, plain PSI does as well as DataSentinel on the categorical faults, because
DataSentinel uses the same threshold there. What DataSentinel adds is sensitivity to numeric changes through the
Wasserstein distance (see the next figure) and control of chance findings. Second, at 10,000 rows Evidently's defaults
find more of the weak categorical changes, with no false alarms on this data.

## How small a change is noticed

`income` is moved by a known amount, 100 datasets per point.

![Share of datasets flagged for each size of shift](images/benchmarks/sensitivity.svg)

| Shift (SD) | DataSentinel, 1,000 | One test per column, p < 0.05, 1,000 | PSI ≥ 0.10, 1,000 | Evidently defaults, 1,000 | DataSentinel, 10,000 | One test per column, p < 0.05, 10,000 | PSI ≥ 0.10, 10,000 | Evidently defaults, 10,000 |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| 0 | 2% | 9% | 0% | 9% | 0% | 4% | 0% | 0% |
| 0.02 | 2% | 8% | 0% | 8% | 0% | 32% | 0% | 0% |
| 0.05 | 6% | 22% | 0% | 22% | 0% | 100% | 0% | 0% |
| 0.1 | 28% | 74% | 0% | 74% | 58% | 100% | 0% | 58% |
| 0.15 | 85% | 95% | 5% | 95% | 100% | 100% | 0% | 100% |
| 0.2 | 98% | 100% | 47% | 100% | 100% | 100% | 7% | 100% |
| 0.3 | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| 0.5 | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

At 10,000 rows the lines of DataSentinel and Evidently lie on top of each other: both then decide by the same Wasserstein threshold.

With 10,000 rows a test alone flags a shift of 0.05 standard deviations 100% of the time. DataSentinel flags it 0% of
the time: such a change is real but usually too small to matter. This is a design decision. Users who need to see tiny
shifts must lower the effect thresholds.

## Decisions of the quality gate

Default policy, contract drafted from the reference.

| Data | PASS, 1,000 | WARNING, 1,000 | BLOCK, 1,000 | PASS, 10,000 | WARNING, 10,000 | BLOCK, 10,000 |
| :-- | --: | --: | --: | --: | --: | --: |
| No fault | 99% | 1% | 0% | 100% | 0% | 0% |
| Missing-value spike | 0% | 100% | 0% | 0% | 100% | 0% |
| Duplicate records | 0% | 0% | 100% | 0% | 0% | 100% |
| Numeric shift | 0% | 67% | 33% | 0% | 63% | 37% |
| Numeric spread | 0% | 61% | 39% | 0% | 58% | 42% |
| Categorical shift | 15% | 85% | 0% | 27% | 73% | 0% |
| Unseen category | 0% | 100% | 0% | 0% | 100% | 0% |
| Schema change | 0% | 24% | 76% | 0% | 38% | 62% |
| Class imbalance | 20% | 80% | 0% | 12% | 88% | 0% |
| Invalid values | 0% | 100% | 0% | 0% | 100% | 0% |
| Three faults at once | 0% | 31% | 69% | 0% | 30% | 70% |

Duplicated records block because the drafted contract demands unique customer ids.

## Impossible values, row by row

Which rows with an impossible value did the statistical detectors flag?

| Injected value | Rows | Bad rows | Found (recall) | Precision |
| :-- | --: | --: | --: | --: |
| `age` = -1 | 1,000 | 472 | 2.1% | 3.3% |
|  | 10,000 | 4,230 | 2.4% | 3.5% |
| `income` = -999 | 1,000 | 829 | 1.2% | 2.5% |
|  | 10,000 | 6,734 | 1.3% | 2.0% |
| `support_calls` = -5 | 1,000 | 640 | 3.0% | 4.2% |
|  | 10,000 | 4,289 | 2.1% | 2.7% |
| `monthly_charges` = 99999 | 1,000 | 581 | 100.0% | 61.0% |
|  | 10,000 | 6,827 | 100.0% | 62.9% |

On clean data 1.5% of the rows are called unusual with 1,000 rows and 1.5% with 10,000. They are the natural tails of skewed
columns. For this reason the default policy reports anomalies and does not act on them.

## Time to a decision

Median seconds from the CSV file to the finished decision, reference already loaded. Two datasets were processed at the same time on two
cores, together with other work, so these are upper estimates. Clean measurements are in the
[performance report](PERFORMANCE_REPORT.md).

| Data | 1,000 rows | 10,000 rows |
| :-- | --: | --: |
| No fault | 0.27 s | 0.44 s |
| Missing-value spike | 0.27 s | 0.89 s |
| Duplicate records | 0.28 s | 0.84 s |
| Numeric shift | 0.27 s | 0.96 s |
| Numeric spread | 0.27 s | 0.74 s |
| Categorical shift | 0.27 s | 0.44 s |
| Unseen category | 0.27 s | 0.45 s |
| Schema change | 0.26 s | 0.45 s |
| Class imbalance | 0.27 s | 0.44 s |
| Invalid values | 0.35 s | 0.44 s |
| Three faults at once | 0.27 s | 0.44 s |

A fault is found in the first analysis of the file that contains it. There is no waiting for a window of data.

## Ranking quality

ROC-AUC / PR-AUC of the continuous drift score, independent of any threshold. The score of DataSentinel is the larger
of PSI and normalised Wasserstein distance; for the tests it is 1 − p.

| Fault | Rows | DataSentinel | One test per column, p < 0.05 | PSI ≥ 0.10 | Evidently defaults |
| :-- | --: | --: | --: | --: | --: |
| Numeric shift | 1,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.999 / 0.971 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Numeric spread | 1,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.999 / 0.952 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Categorical shift | 1,000 | 0.986 / 0.892 | 1.000 / 1.000 | 1.000 / 0.999 | 0.999 / 0.962 |
|  | 10,000 | 0.999 / 0.994 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Unseen category | 1,000 | 0.998 / 0.974 | 1.000 / 1.000 | 1.000 / 1.000 | 0.999 / 0.971 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Class imbalance | 1,000 | 0.984 / 0.851 | 1.000 / 1.000 | 1.000 / 0.999 | 0.999 / 0.970 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |

At 1,000 rows the combined score ranks categorical changes worse than the other scores do. PSI of small samples is noisy, and
the noise floor that corrects the decision is not part of the score. The interface therefore shows the class and the
evidence, not a ranking by score alone.

## Limits of this benchmark

- One generator, thirteen columns, independent rows. No seasonality, no correlated changes, no free text.
- Every faulty dataset has a clearly defined fault. Real incidents are messier.
- The size of the injected faults is a choice. Weaker faults give lower recall; the sensitivity curve shows how.
- Reference and current data have the same size.
- The contract is drafted from clean data of the same generator, which is favourable for the invalid-value results.

## Environment

|  |  |
| :-- | :-- |
| Processor | Intel(R) Xeon(R) Processor @ 2.30GHz, 2 cores |
| Memory | 7.8 GB |
| System | Linux 6.18.44-fc-v5705 |
| Python | 3.13.18 |
| Packages | numpy 2.5.5, pandas 3.1.2, pyarrow 27.0.0, scipy 1.18.1, scikit-learn 1.10.0 |
| Engine revision | `9aa6041` |

Seeds 930,000 and above. 4,200 datasets in 20 minutes on both cores.

## Reproduce

```bash
python -m benchmarks.detection --keep-samples /tmp/samples
# Evidently needs an environment of its own, see benchmarks/evidently_baseline.py
/tmp/evidently/bin/python benchmarks/evidently_baseline.py /tmp/samples
python -m benchmarks.small_samples
python -m benchmarks.report
```

Raw data: [`detection_decisions.csv.gz`](../benchmarks/results/detection_decisions.csv.gz) (one row per judgement),
[`detection_samples.csv`](../benchmarks/results/detection_samples.csv) (one per dataset),
[`detection_summary.csv`](../benchmarks/results/detection_summary.csv) and
[`detection_summary.json`](../benchmarks/results/detection_summary.json).
