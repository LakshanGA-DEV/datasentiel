# Benchmark methodology

Results: [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) and [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

## Question

When a known fault is put into a dataset, does the platform find it in the right place? And how often does it raise an alarm when nothing
is wrong? Both matter: a detector that always alarms has perfect recall.

## Data

[`benchmarks/generator.py`](../benchmarks/generator.py) draws customer records: thirteen columns with normal, log-normal, gamma, Poisson and
two-peaked distributions, categories with unequal shares, a date, an identifier and a label that depends on other columns.

Every sample gets **its own reference**, drawn independently from the same distribution. A fixed reference would hide the noise of the
reference itself.

| Fault | Change | Strength |
|---|---|---|
| Missing-value spike | One column loses values | 8% to 35% of the rows |
| Duplicate records | Rows are overwritten with copies of others | 2% to 15% |
| Numeric shift | One column moves | 0.35 to 1.0 of its standard deviation |
| Numeric spread | One column widens around its mean | factor 1.5 to 2.2 |
| Categorical shift | Rows are recoded to one existing category | 15% to 40% |
| Unseen category | A new category appears | 2% to 15% |
| Schema change | A column is removed, added or turned into text | – |
| Class imbalance | The positive class is relabelled | 60% to 90% of it |
| Invalid values | An impossible value such as age −1 | 0.5% to 4% |
| Broken relation | The values of one column are put on other rows, as after a wrong sort. Its distribution stays exactly the same | – |
| Leaked label | A new column is filled in after the outcome, with a few errors | 0% to 1% wrong |
| Three at once | Three of these in different columns | as above |

Strength, column and rows are drawn from the seed. The generator returns what it changed, and that is the ground truth.

A recoded category can be a weak fault: recoding 15% of the rows to a category that already holds 45% changes its share by only 8 points.

## Scoring

- A decision is made per dataset and column. The faulty column flagged is a true positive; **any other column flagged is a false positive**.
  Duplicates and schema changes are judged per dataset.
- Each fault type is scored on 100 faulty and 100 clean datasets.
- Precision, recall and false-positive rate have Wilson intervals. The interval of F1 comes from resampling whole datasets (2,000 draws),
  because columns of one dataset are not independent.
- ROC-AUC and PR-AUC are given only where a detector has a continuous score.

## Real datasets

[`benchmarks/real_data.py`](../benchmarks/real_data.py) uses six public tables: diamonds, taxi rides, census income (`adult`), white wine, mammography and flights. Two random
parts of the same table differ only by chance, so the truth is known without labels: any reported drift is a false alarm. Then one fault is injected, with the
strengths of the table above. New here are a placeholder written into a numeric column (0.5% to 4% of the rows) and values that are too large by a factor of 1,000.

- No contract is used. Finding a fault must not depend on a rule that already names it.
- A placeholder that lies inside the normal range of the column is not injected. Nobody could tell it from a value.
- The files are fetched at fixed revisions and compared with a SHA-256. Dates and row labels are left out.

## Baselines

All judge the same eleven columns of the same files.

| Baseline | Rule |
|---|---|
| One test per column | KS or chi-square at p < 0.05, no correction |
| PSI ≥ 0.10 | Ten reference deciles, shares floored at 0.0001, no noise floor |
| Evidently 0.7.23 | `ValueDrift` for each column with the library's own automatic choice of method and threshold |

Evidently is used as its documentation describes, without tuning. DataSentinel also runs with its defaults.

## Protection against fooling ourselves

- Tests and development used seeds below 10,000. The evaluation uses seeds from 950,000, and from 960,000 for the real datasets.
- All thresholds of release 1.1 were chosen on development seeds. Then the engine was frozen (commit `0821089`) and measured once. Afterwards only repeated work
  was removed to make it faster: 306 complete results, synthetic and real, were identical to the last digit before and after.
- **Release 1.0 was measured again** on the same new files, with its own code and defaults. Its published numbers came from other seeds (930,000), so they
  differ a little from the ones in the comparison.
- For release 1.0, a first evaluation on seeds from 910,000 exposed two defects with small samples: a large difference that chance explains was still
  called drift, and identifiers were not recognised in datasets of exactly 100 rows. Both were corrected, the old seeds were retired, and
  the published numbers came from new ones. No threshold was changed.
- The reports are written by a program from the result files.
- The generator and the detectors come from the same author, which is a weakness. The generator is short; read it and judge.

## Performance

[`benchmarks/performance.py`](../benchmarks/performance.py) runs each size three times in a fresh process and records wall time and peak
resident memory per stage. The kernel's peak counter is reset between stages. Files are generated beforehand. The number of rows after the
run is compared with the number written, so nothing can be dropped unnoticed.

| Name | Rows | Columns |
|---|---|---|
| small | 10,000 | 13 |
| medium | 200,000 | 13 |
| large | 2,000,000 | 13 |

Two sizes in between serve the scaling estimate, and 13, 52 and 104 columns at 100,000 rows show the effect of width.
