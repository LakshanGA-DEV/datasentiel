# Data contracts

A contract is a list of rules that a dataset must meet. It is versioned: saving a change creates a new version, and old analyses keep
pointing at the version they used.

```yaml
name: customers_ci
description: What the churn model needs from the customer table.
rules:
  - { id: rows, type: row_count, min: 3000, severity: high }
  - { id: id.unique, type: primary_key, columns: [customer_id], severity: critical }
  - { id: age.range, type: value_range, column: age, min: 18, max: 100, severity: high }
  - id: dates.ordered
    type: expression
    expression: "end_date >= start_date"
    severity: high
```

## Rules

Every rule has an `id`, a `type` and a `severity` (`critical`, `high`, `medium`, `low`, `informational`). `description` and
`recommendation` are optional and replace the standard texts.

| Type | Fields | Fails when |
|---|---|---|
| `required_column` | `column` | the column is missing |
| `column_type` | `column`, `expected` | the inferred type differs, or values cannot be read as that type |
| `null_limit` | `column`, `max_fraction` | more values are missing |
| `value_range` | `column`, `min`, `max`, `tolerance` | values lie outside |
| `allowed_values` | `column`, `values`, `tolerance` | other values appear |
| `pattern` | `column`, `regex`, `tolerance` | values do not match completely (RE2 syntax) |
| `unique` | `column` | a value repeats |
| `primary_key` | `columns` | a combination repeats or has a gap |
| `row_count` | `min`, `max` | the number of rows lies outside |
| `freshness` | `column`, `max_age_hours` | the newest date is older |
| `no_extra_columns` | `columns` | a column is not in the list |
| `expression` | `expression`, `tolerance` | the expression is false for a row |
| `matches_reference` | `key`, `columns`, `tolerance`, `allow_new_rows`, `allow_missing_rows` | a row differs from the same row in the reference version, or rows are missing or new |

`tolerance` is the share of rows that may break the rule, 0 by default. Missing values do not break value rules; use `null_limit` for them.

A rule about a column that does not exist **fails**. It is never skipped.

`matches_reference` finds what no other rule can: a value that is allowed, has the right type and is still not the one that was there before,
such as a label that moved to another row. Rows are matched by `key`, which must be unique on both sides. Without `columns` every shared column
is compared. `2` and `2.0` are the same, and so are `2026/01/02` and `2026-01-02`. When no row matches at all, the rule fails. Without a
reference it fails too, except for the version that is itself the reference.

An analysis shows the first rows that break a rule. `GET /analyses/{id}/rules/{rule_id}/rows` returns all of them, page by page.

## Expressions

```
end_date >= start_date
if status == 'shipped' then tracking_id is not null
abs(total - price * quantity) < 0.01 and price > 0
`column with spaces` in ('a', 'b')
```

Arithmetic, comparisons, `and`, `or`, `not`, `in`, `is null`, `if … then …`, and the functions `abs`, `length`, `lower`, `upper` and `trim`. Nulls
follow SQL `CHECK`: a row fails only when the expression is *false*, not when it is unknown. There is no access to Python.
An expression has at most 500 characters.

## Ways to write one

- **Draft from data:** *Contracts → New* proposes rules from a profiled version. Ranges are deliberately wide (extended by the full observed range),
  because new data exceeds old extremes. Placeholders are left out of the ranges. Review the draft: it describes what *was*, not what *should be*.
- **From a finding:** *Make this a rule* on the profile and anomaly pages opens a filled-in rule. When the contract already has a rule of
  this kind for the column, it is replaced and not added twice.
- **Editor** in the web application.
- **As a file** in your repository: `datasentinel contract-pull name > contract.yaml` and `datasentinel contract-push contract.yaml`.
- **From code:** `client.contracts.add_rule("customers_ci", {"id": "age.range", "type": "value_range", "column": "age", "min": 18, "max": 100})`.

A contract has at most 5,000 rules. Archived contracts can be restored, and old versions stay readable.

## Results

Each rule reports expected and actual, the number of checked and failing values, example rows, and a recommendation. Examples are limited
to a few rows and shorten long texts.
