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
  F -- "≥ 0.10" --> P[Potential drift]
  F -- "≥ 0.25" --> S[Significant drift]
```

- **Effect** is PSI (only when above its noise floor) or, for numeric columns, normalised Wasserstein distance. The larger verdict counts.
- **New categories** in at least 1% of the rows count as an effect at the "potential" level.
- When no valid test exists because the counts are too small, a visible effect is reported as "potential" and never as "significant".
- Every classification comes with its reasons in words and all the numbers behind it.

## Handled separately

| What | How |
|---|---|
| Label | Reported as *label shift* and not mixed with feature drift. Set the target column on the dataset |
| Missing values | A change of the missing share by 5 points is potential, by 15 points significant, if the test agrees |
| Schema | Added, removed and retyped columns, and changed order |
| Dates | Not compared: they move forward by nature. Use a freshness rule |
| Identifiers | Integer columns that are nearly consecutive and texts that are nearly all different are left out |

## Settings

| Setting | Default | Meaning |
|---|---|---|
| `alpha` | 0.05 | False discovery rate across the features |
| `psi_potential`, `psi_significant` | 0.10, 0.25 | Customary cut-offs from credit-risk practice |
| `wasserstein_potential`, `wasserstein_significant` | 0.10, 0.25 | In reference standard deviations |
| `missingness_potential`, `missingness_significant` | 0.05, 0.15 | Absolute change of the missing share |
| `unseen_potential` | 0.01 | Share of rows with new categories |
| `min_samples` | 50 | Below this: insufficient evidence |
| `bins` | 10 | Bins for PSI and JSD |

They can be set for each analysis, in the interface under *Drift Analysis → Thresholds*, in the API and in the SDK:

```python
client.compare(dataset.id, reference_version_id=old, config={"drift": {"psi_potential": 0.05}})
```

## What to expect

Measured on synthetic data, see [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md). The short version: shifts of 0.2 standard deviations are
found reliably, shifts of 0.05 are ignored on purpose, and about a fifth of the weak changes in categorical columns is missed with the
default thresholds.

Drift is an observation. It says that the data changed, not that a model got worse or why the change happened.
