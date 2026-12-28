# Drift detection

Compares the current version of a dataset with a reference: a chosen version, or the baseline of the dataset.

## The decision for one column

```mermaid
flowchart TD
  A[Column in both versions] --> B{Comparable?}
  B -- "type changed, date, identifier, free text, empty" --> N[Not compared, with the reason]
  B -- yes --> C{At least 50 values on each side?}
  C -- no --> I[Insufficient evidence]
  C -- yes --> D[Effect sizes and test]
  D --> E{Test rejects after correction?}
  E -- no --> O[No drift]
  E -- yes --> F{Largest effect}
  F -- below the thresholds --> O
  F -- "above the first" --> P[Potential drift]
  F -- "above the second" --> S[Significant drift]
```

- **Effect** is PSI (only when above its noise floor), for numeric columns also the normalised Wasserstein distance, and for categories
  the share of rows that moved to another category. The larger verdict counts.
- **For the label** a class whose share grew or shrank by a factor of 1.5 counts as well. In a rare class few rows move, but the class can halve.
- **New categories** in at least 1% of the rows count as an effect at the "potential" level.
- When no valid test exists because the counts are too small, a visible effect is reported as "potential" and never as "significant".
- Every classification comes with its reasons in words and all the numbers behind it.

## Handled separately

| What | How |
|---|---|
| Label | Reported as *label shift* and not mixed with feature drift. Set the target column on the dataset |
| Relations | Whether pairs of columns still go together as before, also when each column looks unchanged. See below |
| Placeholders | Values such as −999 are read as missing before the comparison. They show up as a changed missing share and not as a giant shift |
| Missing values | A change of the missing share by 5 points is potential, by 15 points significant, if the test agrees |
| Schema | Added, removed and retyped columns, and changed order |
| Dates | Not compared: they move forward by nature. Use a freshness rule |
| Identifiers | Integer columns that are nearly consecutive and texts that are nearly all different are left out |

## Broken relations

After a wrong join or sort every column has the values it always had, only on the wrong rows. DataSentinel compares the correlation of each pair of
columns before and now. A change of 0.10 is *potential*, of 0.25 *significant*, if the test agrees. The report names the pair, for categories
also the value it is about, and both correlations:

> 'monthly_charges' and 'plan' (= premium) no longer go together as before: correlation +0.83, now +0.01.

Pairs with the label are tested as a group of their own: when the label no longer depends on a feature as it did, a trained model is wrong
even though its inputs look fine. How it is calculated: [STATISTICAL_METHODOLOGY.md](STATISTICAL_METHODOLOGY.md#relations-between-columns).

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `alpha` | 0.01 | False discovery rate across the features, and across the pairs |
| `psi_potential`, `psi_significant` | 0.10, 0.25 | Customary cut-offs from credit-risk practice |
| `wasserstein_potential`, `wasserstein_significant` | 0.10, 0.25 | In reference standard deviations |
| `moved_potential`, `moved_significant` | 0.05, 0.15 | Categories: share of rows that moved |
| `class_ratio_potential`, `class_ratio_significant` | 1.5, 2.0 | Label: factor by which a class grew or shrank |
| `relationship_potential`, `relationship_significant` | 0.10, 0.25 | Change of a correlation |
| `relationships` | true | Compare pairs of columns at all |
| `missingness_potential`, `missingness_significant` | 0.05, 0.15 | Absolute change of the missing share |
| `unseen_potential` | 0.01 | Share of rows with new categories |
| `min_samples` | 50 | Below this: insufficient evidence |
| `bins` | 10 | Bins for PSI and JSD |

They can be set for each analysis, in the interface under *Drift Analysis → Thresholds*, in the API and in the SDK:

```python
client.compare(dataset.id, reference_version_id=old, config={"drift": {"psi_potential": 0.05}})
```

## What to expect

Measured on synthetic and on real data, see [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md). The short version: shifts of 0.2 standard deviations and
categories that take over 5% of the rows are found reliably from 1,000 rows on, and shifts of 0.05 are ignored on purpose. A weak relation
needs more rows: one with a correlation of 0.16 is noticed in about half of the cases with 1,000 rows and almost always with 3,000.

Drift is an observation. It says that the data changed, not that a model got worse or why the change happened.
