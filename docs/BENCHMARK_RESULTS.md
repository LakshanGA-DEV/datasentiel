# Benchmark results

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

4,600 synthetic datasets went through the complete pipeline: CSV file, ingestion, profile, a contract drafted
from the reference, drift, anomalies and the gate with its default policy. How the faults are made and how the
numbers are computed is described in [BENCHMARK_METHODOLOGY.md](BENCHMARK_METHODOLOGY.md).

Most of this page is about **synthetic data from one generator**, where the truth is known. [Six real datasets](#real-datasets) with
injected faults follow further down. Neither predicts accuracy on your data.

## In short

- **Everything found with 10,000 rows**, all eleven fault types in 100 of 100 datasets each. With 1,000 rows the exceptions are: invalid values 99%, broken relation 89%, leaked label 99%.
- **Few false alarms.** Of 300 clean datasets with 1,000 rows, 1.7% raised a drift alarm for a column and 1.7% one for a relation; with
  10,000 rows none did. Testing every column at p < 0.05 raised one on 38% and 38%.
- **Better than release 1.0** on the same files: recall 95.7% → 99.9%, F1 0.970 → 0.995 for the faults that both look for. With the two new
  kinds of faults, F1 went from 0.872 to 0.993.
- **Placeholders are found row by row:** 100% of them (1.0: 29%), while the share of ordinary rows called unusual fell from 1.53% to 0.19%.
- **Real data:** 97% of 1,100 injected faults found, 1 false alarm in 300 comparisons without a fault.

## Release 1.0 and 1.1 on the same files

Both engines judged identical files with their own defaults. Neither had seen these seeds.

| Release | Precision | Recall | F1 | F1 with the two new faults | Clean datasets with a drift alarm, 1,000 / 10,000 rows | Placeholder rows found | Clean rows called unusual |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| 1.0 | 98.4% | 95.7% | 0.970 | 0.872 | 2.3% / 0.0% | 28.6% / 29.7% | 1.55% / 1.53% |
| 1.1 | 99.1% | 99.9% | 0.995 | 0.993 | 1.7% / 0.0% | 100.0% / 100.0% | 0.17% / 0.19% |

Precision, recall and F1 count every judgement on both sizes together. The first three leave out the two faults that 1.0 did not
look for; the fourth counts them as missed by 1.0.

Recall / F1 by fault:

| Fault | 1.0, 1,000 rows | 1.1, 1,000 rows | 1.0, 10,000 rows | 1.1, 10,000 rows |
| :-- | --: | --: | --: | --: |
| Missing-value spike | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 |
| Duplicate records | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 |
| Numeric shift | 100% / 0.980 | 100% / 0.985 | 100% / 1.000 | 100% / 1.000 |
| Numeric spread | 100% / 0.952 | 100% / 0.971 | 100% / 1.000 | 100% / 1.000 |
| Categorical shift | 80% / 0.865 | 100% / 0.980 | 83% / 0.907 | 100% / 1.000 |
| Unseen category | 100% / 0.980 | 100% / 0.990 | 100% / 1.000 | 100% / 1.000 |
| Schema change | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 | 100% / 1.000 |
| Class imbalance | 77% / 0.846 | 100% / 0.990 | 84% / 0.913 | 100% / 1.000 |
| Invalid values | 99% / 0.995 | 99% / 0.995 | 100% / 1.000 | 100% / 1.000 |
| Broken relation | not checked | 89% / 0.937 | not checked | 100% / 1.000 |
| Leaked label | not checked | 99% / 0.995 | not checked | 100% / 1.000 |

## Detection by fault type

DataSentinel only. Each row compares 100 faulty datasets with 100 clean ones. Drift, missing values and invalid values are
judged per column, so a wrong column counts as a false positive. The intervals are 95%.

| Fault | Rows | TP | FP | FN | TN | Precision | Recall (TPR) | Recall, 95% interval, % | F1 | F1, 95% interval | FPR |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: | --: |
| Missing-value spike | 1,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Duplicate records | 1,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Numeric shift | 1,000 | 100 | 3 | 0 | 2097 | 97.1% | 100.0% | 96–100 | 0.985 | 0.966–1.000 | 0.14% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Numeric spread | 1,000 | 100 | 6 | 0 | 2094 | 94.3% | 100.0% | 96–100 | 0.971 | 0.943–0.995 | 0.29% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Categorical shift | 1,000 | 100 | 4 | 0 | 2096 | 96.2% | 100.0% | 96–100 | 0.980 | 0.962–0.995 | 0.19% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Unseen category | 1,000 | 100 | 2 | 0 | 2098 | 98.0% | 100.0% | 96–100 | 0.990 | 0.976–1.000 | 0.10% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Schema change | 1,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Class imbalance | 1,000 | 100 | 2 | 0 | 2098 | 98.0% | 100.0% | 96–100 | 0.990 | 0.976–1.000 | 0.10% |
|  | 10,000 | 100 | 0 | 0 | 2100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Invalid values | 1,000 | 99 | 0 | 1 | 700 | 100.0% | 99.0% | 95–100 | 0.995 | 0.985–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 700 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Broken relation | 1,000 | 89 | 1 | 11 | 99 | 98.9% | 89.0% | 81–94 | 0.937 | 0.900–0.969 | 1.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |
| Leaked label | 1,000 | 99 | 0 | 1 | 100 | 100.0% | 99.0% | 95–100 | 0.995 | 0.985–1.000 | 0.00% |
|  | 10,000 | 100 | 0 | 0 | 100 | 100.0% | 100.0% | 96–100 | 1.000 | 1.000–1.000 | 0.00% |

An upper or lower limit at 100% or 0% still has room for error: 100 hits in 100 trials is compatible with a true
rate of 96%.

## False alarms on clean data

Share of clean datasets where at least one of 11 columns was reported as drifted. In brackets: 95% interval, %.

| Detector | 1,000 rows | 10,000 rows |
| :-- | --: | --: |
| DataSentinel | 1.7% (1–4) | 0.0% (0–1) |
| One test per column, p < 0.05 | 38.3% (33–44) | 37.7% (32–43) |
| PSI ≥ 0.10 | 0.0% (0–1) | 0.0% (0–1) |
| Evidently defaults | 73.0% (68–78) | 0.0% (0–1) |

Smaller datasets are noisier. Clean data again, 200 datasets per size:

| Rows | Drift alarm | Gate did not say PASS |
| :-- | --: | --: |
| 100 | 1.0% | 2.0% |
| 200 | 1.0% | 6.5% |
| 300 | 2.5% | 7.0% |
| 500 | 3.0% | 6.0% |

![Share of clean datasets with a false drift alarm](images/benchmarks/false-alarms.svg)

Evidently 0.7.23 uses hypothesis tests up to 1,000 rows and distances above. Its chi-square test treats the reference
as exact and ignores that the reference is a sample too. With two samples of equal size this rejects about 31% of
unchanged columns with five categories and 22% with three. Measured here: 34% for `region` (five) and 22% for `plan` (three). At 10,000
rows it raised no false alarm.

## Comparison on distribution changes

Recall / precision / F1. All detectors judge the same columns of the same datasets.

| Fault | Rows | DataSentinel | One test per column, p < 0.05 | PSI ≥ 0.10 | Evidently defaults |
| :-- | --: | --: | --: | --: | --: |
| Numeric shift | 1,000 | 100% / 97% / 0.99 | 100% / 50% / 0.67 | 99% / 100% / 0.99 | 100% / 28% / 0.43 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 52% / 0.68 | 100% / 100% / 1.00 | 100% / 100% / 1.00 |
| Numeric spread | 1,000 | 100% / 94% / 0.97 | 100% / 51% / 0.68 | 100% / 100% / 1.00 | 100% / 28% / 0.44 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 56% / 0.72 | 100% / 100% / 1.00 | 100% / 100% / 1.00 |
| Categorical shift | 1,000 | 100% / 96% / 0.98 | 100% / 53% / 0.69 | 80% / 100% / 0.89 | 100% / 30% / 0.47 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 54% / 0.70 | 83% / 100% / 0.91 | 88% / 100% / 0.94 |
| Unseen category | 1,000 | 100% / 98% / 0.99 | 100% / 53% / 0.69 | 97% / 100% / 0.98 | 100% / 30% / 0.47 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 52% / 0.68 | 100% / 100% / 1.00 | 98% / 100% / 0.99 |
| Class imbalance | 1,000 | 100% / 98% / 0.99 | 100% / 52% / 0.68 | 78% / 100% / 0.88 | 100% / 29% / 0.45 |
|  | 10,000 | 100% / 100% / 1.00 | 100% / 56% / 0.72 | 84% / 100% / 0.91 | 93% / 100% / 0.96 |

With 10,000 rows DataSentinel finds every one of these changes without a false alarm. Evidently's defaults miss some of the weaker categorical ones there, and
PSI alone misses more. With 1,000 rows PSI alone is slightly more precise on numeric columns, because DataSentinel raises a few chance alarms; in exchange PSI
overlooks a fifth of the weak categorical changes and notices small shifts later (next figure). All detectors run with their defaults, and all of them can be tuned.

## How small a change is noticed

`income` is moved by a known amount, 100 datasets per point.

![Share of datasets flagged for each size of shift](images/benchmarks/sensitivity.svg)

| Shift (SD) | DataSentinel, 1,000 | One test per column, p < 0.05, 1,000 | PSI ≥ 0.10, 1,000 | Evidently defaults, 1,000 | DataSentinel, 10,000 | One test per column, p < 0.05, 10,000 | PSI ≥ 0.10, 10,000 | Evidently defaults, 10,000 |
| :-- | --: | --: | --: | --: | --: | --: | --: | --: |
| 0 | 0% | 5% | 0% | 5% | 0% | 5% | 0% | 0% |
| 0.02 | 1% | 10% | 0% | 10% | 0% | 25% | 0% | 0% |
| 0.05 | 2% | 27% | 0% | 27% | 0% | 97% | 0% | 0% |
| 0.1 | 22% | 74% | 1% | 74% | 65% | 100% | 0% | 55% |
| 0.15 | 64% | 96% | 5% | 96% | 100% | 100% | 0% | 100% |
| 0.2 | 94% | 100% | 48% | 100% | 100% | 100% | 3% | 100% |
| 0.3 | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| 0.5 | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

At 10,000 rows DataSentinel and Evidently behave almost alike: both then decide by the same Wasserstein threshold of 0.1.

With 10,000 rows a test alone flags a shift of 0.05 standard deviations 97% of the time. DataSentinel flags it 0% of
the time: such a change is real but usually too small to matter. This is a design decision. Users who need to see tiny
shifts must lower the effect thresholds.

## Decisions of the quality gate

Default policy, contract drafted from the reference.

| Data | PASS, 1,000 | WARNING, 1,000 | BLOCK, 1,000 | PASS, 10,000 | WARNING, 10,000 | BLOCK, 10,000 |
| :-- | --: | --: | --: | --: | --: | --: |
| No fault | 97% | 3% | 0% | 100% | 0% | 0% |
| Missing-value spike | 0% | 100% | 0% | 0% | 100% | 0% |
| Duplicate records | 0% | 0% | 100% | 0% | 0% | 100% |
| Numeric shift | 0% | 50% | 50% | 0% | 58% | 42% |
| Numeric spread | 0% | 50% | 50% | 0% | 55% | 45% |
| Categorical shift | 0% | 100% | 0% | 0% | 100% | 0% |
| Unseen category | 0% | 100% | 0% | 0% | 100% | 0% |
| Schema change | 0% | 36% | 64% | 0% | 32% | 68% |
| Class imbalance | 0% | 100% | 0% | 0% | 100% | 0% |
| Invalid values | 1% | 99% | 0% | 0% | 100% | 0% |
| Broken relation | 11% | 89% | 0% | 0% | 100% | 0% |
| Leaked label | 0% | 100% | 0% | 0% | 100% | 0% |
| Three faults at once | 0% | 23% | 77% | 0% | 27% | 73% |

Duplicated records block because the drafted contract demands unique customer ids.

## Impossible values, row by row

Which rows with an impossible value did anomaly detection flag, without help from the contract?

| Injected value | Rows | Bad rows | Found (recall) | Precision |
| :-- | --: | --: | --: | --: |
| `age` = -1 | 1,000 | 670 | 100.0% | 94.4% |
|  | 10,000 | 5,706 | 100.0% | 93.1% |
| `income` = -999 | 1,000 | 605 | 100.0% | 94.4% |
|  | 10,000 | 5,012 | 100.0% | 91.8% |
| `support_calls` = -5 | 1,000 | 460 | 100.0% | 94.8% |
|  | 10,000 | 5,496 | 100.0% | 94.7% |
| `monthly_charges` = 99999 | 1,000 | 659 | 100.0% | 96.5% |
|  | 10,000 | 6,459 | 100.0% | 92.4% |

On clean data 0.17% of the rows are called unusual with 1,000 rows and 0.19% with 10,000. They are the natural tails of
skewed columns, and they are most of the other rows flagged here. The four injected values are typical fillers or lone negatives at the edge of a column. Wrong values that look
like all others are not found this way.

## Real datasets

Six public datasets, each split at random into a reference and a current part of up to 5,000 rows. The two parts differ only by chance, so
**every reported drift is a false alarm**. Then one fault was put into the current part. No contract was used. 1,400 comparisons for each release.

| Fault | Comparisons | Found by 1.0 | Found by 1.1 | 95% interval, % |
| :-- | --: | --: | --: | --: |
| Missing-value spike | 150 | 100.0% | 100.0% | 98–100 |
| Duplicate records | 150 | 100.0% | 100.0% | 98–100 |
| Numeric shift | 150 | 100.0% | 100.0% | 98–100 |
| Categorical shift | 125 | 68.8% | 80.8% | 73–87 |
| Unseen category | 125 | 100.0% | 100.0% | 97–100 |
| Broken relation | 125 | not checked | 100.0% | 97–100 |
| Placeholder written into a column | 150 | 37.3% | 96.0% | 92–98 |
| Values in another unit | 125 | 100.0% | 100.0% | 97–100 |

The categorical shifts that 1.1 missed are all in `mammography` (16) and `taxis` (8). There one value already holds most of the rows. Recoding more rows to it changes
few of them, sometimes fewer than the threshold of 5%.

Without a fault, release 1.0 raised a false alarm in 0 of 300 comparisons and release 1.1 in 1:

| Dataset | Rows | Columns | False alarms, 1.0 | 1.1 | Rows called unusual, 1.0 | 1.1 |
| :-- | --: | --: | --: | --: | --: | --: |
| `diamonds` | 53,940 | 10 | 0 of 50 | 0 of 50 | 4.5% | 1.6% |
| `taxis` | 6,433 | 12 | 0 of 50 | 0 of 50 | 11.5% | 4.0% |
| `adult` | 48,842 | 15 | 0 of 50 | 0 of 50 | over 1,000 rows | over 1,000 rows |
| `wine` | 4,898 | 12 | 0 of 50 | 1 of 50 | 4.7% | 3.6% |
| `mammography` | 11,183 | 7 | 0 of 50 | 0 of 50 | over 1,000 rows | over 1,000 rows |
| `flights` | 336,776 | 17 | 0 of 50 | 0 of 50 | 14.1% | 13.9% |

Rows called unusual in real data are not necessarily errors of the detector: `adult`, for example, writes `?` for unknown values and 99999 for very
high gains, and both are now recognised as placeholders. Nobody has labelled these rows, so no precision is given.

Sources with their exact revision and a hash are in [`benchmarks/real_data.py`](../benchmarks/real_data.py). The files are downloaded when the benchmark runs
and are not part of this repository.

## Time to a decision

Median seconds from the CSV file to the finished decision, reference already loaded. Two datasets were processed at the same time on two
cores, together with other work, so these are upper estimates. Clean measurements are in the
[performance report](PERFORMANCE_REPORT.md).

| Data | 1,000 rows | 10,000 rows |
| :-- | --: | --: |
| No fault | 0.50 s | 1.26 s |
| Missing-value spike | 0.69 s | 1.83 s |
| Duplicate records | 0.58 s | 0.88 s |
| Numeric shift | 0.45 s | 0.81 s |
| Numeric spread | 0.46 s | 0.78 s |
| Categorical shift | 0.41 s | 0.81 s |
| Unseen category | 0.38 s | 0.76 s |
| Schema change | 0.39 s | 0.86 s |
| Class imbalance | 0.60 s | 0.91 s |
| Invalid values | 0.67 s | 0.88 s |
| Broken relation | 0.82 s | 0.83 s |
| Leaked label | 0.99 s | 0.79 s |
| Three faults at once | 0.92 s | 0.81 s |

A fault is found in the first analysis of the file that contains it. There is no waiting for a window of data.

## Ranking quality

ROC-AUC / PR-AUC of the continuous drift score, independent of any threshold. The score of DataSentinel is the larger
of PSI and normalised Wasserstein distance; for the tests it is 1 − p.

| Fault | Rows | DataSentinel | One test per column, p < 0.05 | PSI ≥ 0.10 | Evidently defaults |
| :-- | --: | --: | --: | --: | --: |
| Numeric shift | 1,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Numeric spread | 1,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.990 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Categorical shift | 1,000 | 0.967 / 0.845 | 1.000 / 1.000 | 0.999 / 0.988 | 1.000 / 1.000 |
|  | 10,000 | 0.999 / 0.992 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Unseen category | 1,000 | 0.994 / 0.948 | 1.000 / 0.999 | 1.000 / 1.000 | 1.000 / 1.000 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| Class imbalance | 1,000 | 0.973 / 0.798 | 1.000 / 1.000 | 1.000 / 0.998 | 1.000 / 0.989 |
|  | 10,000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |

At 1,000 rows the combined score ranks categorical changes worse than the other scores do. PSI of small samples is noisy, and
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

|  |  |
| :-- | :-- |
| Processor | Intel(R) Xeon(R) Processor @ 2.30GHz, 2 cores |
| Memory | 7.8 GB |
| System | Linux 6.18.44-fc-v5796 |
| Python | 3.13.18 |
| Packages | numpy 2.5.5, pandas 3.1.2, pyarrow 27.0.0, scipy 1.18.1, scikit-learn 1.10.0 |
| Engine revision | `0821089` |

Seeds 950,000 and above. 4,600 datasets in 46 minutes on both cores.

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
