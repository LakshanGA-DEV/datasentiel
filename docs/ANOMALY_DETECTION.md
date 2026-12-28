# Anomaly detection

Finds rows with unusual values. **Unusual does not mean wrong**, and wrong values are often not unusual: use contracts for rules you know.

| Method | A value is unusual when | Default | Not used when |
|---|---|---|---|
| Robust z-score | `0.6745 · abs(x − median) / MAD` is above the threshold | 5.0 | more than half of the values are identical |
| IQR fences | it lies further than `k` interquartile ranges beyond the quartiles | 3.0 | the interquartile range is zero |
| Z-score | `abs(x − mean) / sd` is above the threshold | 4.0 | abs(skewness) > 1 or excess kurtosis > 3, because a z-score would mislead |
| Placeholder | the value stands for "missing": a lone negative such as −1, a run of nines such as 99999, `?` in a text column | on | never |
| Isolation Forest | the row is isolated by few random splits (score above the threshold) | 0.65 | fewer than 2 numeric columns or 100 rows |

- The first three look at one column at a time. Isolation Forest looks at the combination of all numeric columns.
- **Long tails.** Incomes, prices and durations have many small and few large values. Such a column is judged on a square root, cube root or
  logarithmic scale when the bulk of its values is clearly more symmetric there. The result names the scale, and limits are shown in the original unit.
- **Placeholders** are recognised by habit *and* position: a typical filler at the very edge of the column, away from the other values. Only patterns
  that are hardly ever real data are flagged. Doubtful ones appear in the profile as a question.
- Columns that look like identifiers or never vary are left out. Missing values are replaced by the median for Isolation Forest only.
- The forest has 200 trees, each built on 256 random rows, and a fixed seed. Every row is scored. The same file always gives the same result.
- A method that does not suit a column is **skipped and listed with its reason**.
- The severity follows the agreement: one method is low, two are medium, three or more are high.
- All unusual rows are counted. The 200 strongest are listed, and the interface says so.

When a contract is applied, the result also shows how unusual rows and rule violations overlap: rows that only one of the two found
show what the other approach misses.

## What to expect

On clean synthetic data about two rows in a thousand are flagged. Real data has more of them. The default policy lists unusual rows without acting on
them, and warns about placeholders. A wrong value that looks like any other, such as an age of 34 instead of 43, is not found by these methods. See [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md#impossible-values-row-by-row).
