# Quality scoring and the quality gate

## Six dimensions

Each is a number from 0 to 100, or empty when there is no evidence.

| Dimension | Weight | Formula | Evidence needed |
|---|---|---|---|
| Completeness | 0.20 | 100 × (1 − (missing cells + placeholders) ÷ all cells) | the data |
| Validity | 0.25 | 100 × (1 − failed value checks ÷ all value checks) | the data; much stronger with a contract |
| Uniqueness | 0.10 | 100 × (1 − worst duplicate share among rows and declared keys) | the data |
| Consistency | 0.10 | 100 × (1 − malformed row share) × (1 − share of text values with variant spelling) | the data |
| Schema compliance | 0.20 | passed schema rules ÷ all schema rules, or 1 − schema changes ÷ columns | contract or reference |
| Statistical stability | 0.15 | 100 × (1 − (significant + ½ potential drifts) ÷ evaluated columns); the relations between columns count as one more column | reference |

The overall score is the weighted mean of the dimensions **that have evidence**. The *coverage* next to it says how much of the total
weight that was. A score of 98 at 65% coverage is a different statement from 98 at 100%.

Every dimension shows its formula, its weight, the points it adds and the findings behind it. Weights belong to the policy.

A mean can hide one severe problem, so the score never decides alone: with critical violations present, a warning is attached to
the score, and the gate looks at each finding.

## The gate

A policy turns findings into **PASS**, **WARNING** or **BLOCK**. The worst finding wins.

| Finding | Default |
|---|---|
| Failed rule, critical | block |
| Failed rule, high or medium | warn |
| Failed rule, low or informational | ignore |
| Score below 60 / below 85 | block / warn |
| Significant or potential drift, label shift, changed missing share, schema change | warn |
| Pairs of columns that no longer go together | warn |
| Placeholders or infinite values stored as data | warn |
| A column that gives the label away | warn |
| A column could not be checked for drift | warn |
| Problems while reading the file | warn |
| More than 1% duplicated rows | warn |
| More than 5% unusual rows | ignore |
| No contract applied | warn |
| No reference compared | ignore |

Every action can be set to *ignore*, *warn* or *block*. A policy can also set a minimum for each dimension and the largest share of
drifting features. Two policies come with a new workspace: a balanced one and a strict one.

**Ignored findings stay visible** in the interface, the reports and on the command line, so a PASS without a drift check says that no
reference was compared.

Every report starts with the decision **in plain words**: what to do, the most important findings, and where to start.

## The same input gives the same decision

The decision carries a SHA-256 over the evidence and the policy, without ids or times. Repeating an analysis with the same file, contract,
policy, reference and settings gives the same hash. Freshness rules are the exception by design: they compare with the time of the request,
which is stored.
