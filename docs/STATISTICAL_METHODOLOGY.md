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
| Normalised Wasserstein | the same divided by the spread of the reference | the same, in standard deviations |
| Share of rows moved | `½ Σ abs(p − q)` over the categories (total variation distance) | the smallest share of rows that would have to change category |
| Class ratio (label only) | share of a class now ÷ before, or the inverse | 2 means that a class doubled or halved |
| Correlation | see [Relations between columns](#relations-between-columns) | how strongly two columns go together, −1 to +1 |

**Spread.** The standard deviation after far outliers are pulled in to three interquartile ranges beyond the quartiles. Otherwise one absurd
value in the reference would inflate the unit in which every movement is measured, and hide a real shift.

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
| New category | the chance that all rows of the most frequent new category land in the current sample if nothing changed | exact, by counting |
| Missing share | two-proportion z-test | normal |
| Relation of two columns | difference of two correlations ÷ its standard error | normal |

The chi-square test is used only when Cochran's rule holds: no expected count below 1 and at least 80% of them at 5 or more.
Rare categories are pooled first. When the rule still fails, no p-value is reported and the change can at most be "potential".
Pooling would hide a new rare category, which is why it has a test of its own. A column with both tests gets the smaller p-value times two.

**Many columns.** Testing 20 columns at 5% finds something in 64% of unchanged datasets. The p-values of all features are adjusted
with Benjamini-Hochberg, which controls the expected share of false discoveries, at 1% by default. Labels, missing shares and relations form
families of their own.

## Relations between columns

Two datasets can agree in every single column and still describe different worlds: shuffle one column, and only its relations to the others are
gone. A wrong join or sort does exactly this.

- **Signals.** A numeric column becomes its ranks. A category becomes a yes/no signal for each of its up to eight most frequent values.
- **Relation.** The correlation of two signals. For two numeric columns this is Spearman's rho.
- **Test.** The variance of a correlation is estimated from the influence function `x·y − r/2·(x² + y²)` of the standardised values. It needs
  no assumption about the distributions, unlike Fisher's z. The difference of the two correlations is divided by the combined standard error.
- **Many pairs.** For a pair of categories the smallest p-value counts, multiplied by the number of signal pairs. Then Benjamini-Hochberg runs
  over the pairs with the label and over all others separately, and the two groups share the error rate.
- **Limits.** At least 200 rows on each side and 50 rows for a category. Up to 40 columns. Above 50,000 rows evenly spaced rows are used.

## Columns that give the label away

Each column alone predicts the label with a small decision tree, scored on rows that the tree has not seen (three folds). For classes the score is
balanced accuracy, for numbers R², both rescaled so that guessing gives 0. From 0.95 the column is reported. A tree finds relations that go up and
down again, which a correlation misses.

## Intervals

- Difference of means: Welch interval, unequal variances.
- Difference of missing shares: Newcombe's hybrid score interval, which behaves near 0% and 100%.

## Assumptions and limits

- Rows are treated as **independent**. Time series and repeated measurements of the same customer violate this. The tests are then too
  eager.
- The KS test assumes continuous data. With many ties its p-value is too large, so it errs on the side of silence.
- A p-value says how surprising the data would be without change. It is not the probability of drift.
- Relations are compared in pairs. A change that shows only in three columns together is not seen.
- A correlation measures relations that rise or fall. A relation that goes up and then down can break unnoticed.
- The default effect thresholds are conventions of practice, not results of theory.

## How this is verified

| Check | Where |
|---|---|
| KS statistic, exact and asymptotic p-value, Wasserstein, JSD, chi-square, Benjamini-Hochberg, Welch interval agree with SciPy on random samples | `tests/engine/test_metrics.py` |
| Newcombe interval reproduces a published example | `tests/engine/test_metrics.py` |
| Hand-computed PSI and Wasserstein values | `tests/engine/test_metrics.py` |
| PSI noise floor covers the promised share of simulated samples | `tests/engine/test_metrics.py` |
| False alarms over repeated clean datasets stay at the nominal rate, also with 100 rows | `tests/engine/test_drift.py` |
| Correlations agree with SciPy's Spearman; shuffled columns are found, unchanged ones are not | `tests/engine/test_hidden_problems.py` |
| Detection and false alarms on 4,600 synthetic datasets with known faults and on six real ones | [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) |
