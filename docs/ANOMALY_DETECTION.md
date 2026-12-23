# Anomaly detection

Finds rows with unusual values. **Unusual does not mean wrong**, and wrong values are often not unusual: use contracts for rules you know.

| Method | A value is unusual when | Default | Not used when |
|---|---|---|---|
| Robust z-score | `0.6745 · abs(x − median) / MAD` is above the threshold | 5.0 | more than half of the values are identical |
| IQR fences | it lies further than `k` interquartile ranges beyond the quartiles | 3.0 | the interquartile range is zero |
| Z-score | `abs(x − mean) / sd` is above the threshold | 4.0 | abs(skewness) > 1 or excess kurtosis > 3, because a z-score would mislead |
| Isolation Forest | the row is isolated by few random splits (score above the threshold) | 0.65 | fewer than 2 numeric columns or 100 rows |

- The first three look at one column at a time. Isolation Forest looks at the combination of all numeric columns.
- Columns that look like identifiers are left out. Missing values are replaced by the median for Isolation Forest only.
- The forest has 200 trees, each built on 256 random rows, and a fixed seed. Every row is scored. The same file always gives the same result.
- A method that does not suit a column is **skipped and listed with its reason**.
- The severity follows the agreement: one method is low, two are medium, three or more are high.
- All unusual rows are counted. The 200 strongest are listed, and the interface says so.

When a contract is applied, the result also shows how unusual rows and rule violations overlap: rows that only one of the two found
show what the other approach misses.

## What to expect

On clean synthetic data about 1.5% of the rows are flagged, because skewed columns have long tails by nature. For this reason the default
policy lists anomalies without acting on them. Placeholder values close to real ones, such as an age of −1, are almost never found by
these methods. See [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md#impossible-values-row-by-row).
