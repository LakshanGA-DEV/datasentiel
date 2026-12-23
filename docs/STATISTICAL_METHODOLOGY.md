# Statistical methodology

What is computed, from which definition, and how it is checked. The code is in
[`backend/datasentinel_engine/drift/metrics.py`](../backend/datasentinel_engine/drift/metrics.py). How the numbers become a
classification is described in [DRIFT_DETECTION.md](DRIFT_DETECTION.md).

Notation: `n` reference values, `m` current values, `p` and `q` their shares per bin or category.

## Effect sizes

| Measure | Definition | Reads as |
|---|---|---|
| Population stability index | `Σ (p − q) · ln(p / q)` | 0 when identical, no upper limit |
| Jensen-Shannon divergence | mean of the two relative entropies to `(p + q) / 2`, base 2 | 0 identical, 1 disjoint |
| Wasserstein distance | area between the two distribution functions | how far values moved on average, in the unit of the column |
| Normalised Wasserstein | the same divided by the reference standard deviation | the same, in standard deviations |

**Bins.** PSI and JSD use ten bins at the quantiles of the *reference*, open at both ends. Repeated quantiles collapse into one edge.
Numeric columns with at most ten distinct values are compared as categories.

**Empty bins.** PSI is infinite when a share is zero. Half an observation is added to each bin (the Jeffreys prior). Its influence
fades as the sample grows, unlike a fixed epsilon.

**Noise floor of PSI.** When nothing changed, `PSI / (1/n + 1/m)` is approximately chi-square distributed with `bins − 1` degrees of
freedom (B. Yurdakul, *Statistical Properties of Population Stability Index*, Western Michigan University, 2018). DataSentinel
computes the 95% point of that distribution for the sample sizes at hand. A PSI below it is what sampling noise alone produces and does
not count as evidence, whatever the threshold says. In simulation the floor covers 93% to 97% of unchanged samples.

## Hypothesis tests

| Data | Test | p-value |
|---|---|---|
| Numeric | two-sample Kolmogorov-Smirnov | exact by counting lattice paths up to 1,000 values per side, asymptotic with Stephens' correction above |
| Categorical | chi-square test of homogeneity | chi-square with `k − 1` degrees of freedom |
| Missing share | two-proportion z-test | normal |

The chi-square test is used only when Cochran's rule holds: no expected count below 1 and at least 80% of them at 5 or more.
Rare categories are pooled first. When the rule still fails, no p-value is reported and the change can at most be "potential".

**Many columns.** Testing 20 columns at 5% finds something in 64% of unchanged datasets. The p-values of all features are adjusted
with Benjamini-Hochberg, which controls the expected share of false discoveries. Labels and missing shares form families of their own.

## Intervals

- Difference of means: Welch interval, unequal variances.
- Difference of missing shares: Newcombe's hybrid score interval, which behaves near 0% and 100%.

## Assumptions and limits

- Rows are treated as **independent**. Time series and repeated measurements of the same customer violate this. The tests are then too
  eager.
- The KS test assumes continuous data. With many ties its p-value is too large, so it errs on the side of silence.
- A p-value says how surprising the data would be without change. It is not the probability of drift.
- Columns are compared one by one. A change in how two columns relate to each other, with both unchanged on their own, is not seen.
- The default effect thresholds are conventions of practice, not results of theory.

## How this is verified

| Check | Where |
|---|---|
| KS statistic, exact and asymptotic p-value, Wasserstein, JSD, chi-square, Benjamini-Hochberg, Welch interval agree with SciPy on random samples | `tests/engine/test_metrics.py` |
| Newcombe interval reproduces a published example | `tests/engine/test_metrics.py` |
| Hand-computed PSI and Wasserstein values | `tests/engine/test_metrics.py` |
| PSI noise floor covers the promised share of simulated samples | `tests/engine/test_metrics.py` |
| False alarms over repeated clean datasets stay at the nominal rate, also with 100 rows | `tests/engine/test_drift.py` |
| Detection and false alarms on 4,200 datasets with known faults | [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) |
