# Changelog

## Unreleased

- **Rule `matches_reference`.** Compares every row with the same row in the reference version. Finds changed labels and values that are allowed but not
  what they were.
- **Label check.** On request, looks for labels that the other columns speak against, tests itself on the same data first, and says how far its answer
  can be trusted. The policy decides what suspect labels mean; the default is a warning. See [LABEL_CHECK.md](docs/LABEL_CHECK.md).
- **All rows that break a rule**, page by page: `GET /analyses/{id}/rules/{rule_id}/rows`, `client.analyses.rows()` in the SDK.
- **Columns kept as text.** `text_columns` in the API, `--text-column` on the command line and *Keep as text* on the upload page keep a CSV column exactly as
  written. `None`, `007` and `1.0` stay what they are.
- Fixed: `allowed_values` refused every row when the contract said `True`, `1.0`, `+1` or a date in the spelling of the file.
- The label check names up to 5,000 rows (was 1,000).
- A landing page at `/landing.html`, linked from the sign-in page.

## 1.1.0 – 29 December 2026

### Finds more

- **Broken relations.** Pairs of columns that no longer go together, for example after a wrong join, although every column looks unchanged.
- **Placeholders.** Values such as −1, −999, 99999, `?` or 1900-01-01 are recognised as missing. They no longer distort drift, ranges and scores.
- **Columns that give the label away.** Each column alone tries to predict the label on rows it has not seen.
- **Changes in categories.** Judged by the share of rows that moved, next to PSI. New categories have an exact test of their own.
- **Changes in a rare class.** A class of the label that halves or doubles is reported even when few rows moved.
- **Hints** about personal data, typing errors, formatted numbers and a header that looks like data.

### Raises fewer false alarms

- The false discovery rate is 1% (was 5%). Set `alpha` to 0.05 to get the old behaviour.
- Long-tailed columns are judged for unusual values on a compressed scale.
- Outliers in the reference no longer hide a shift, and constant columns no longer confuse Isolation Forest.

### New in the application

- History of a dataset over its versions, with one column followed through all of them
- *Make this a rule*: from a finding to a contract rule
- Repair script in pandas, to read and run yourself
- Archive, restore and erase for good
- Reports and decisions in plain words, first steps, a guide, linkable tabs
- An API reference that works offline
- Every page passes the automatic WCAG 2.2 AA check of axe, and the browser tests repeat it
- SDK and command line: `history`, `clean`, `add_rule`, `restore`, `erase`
- A fifth version of the sample customers, with a broken relation and a leaked label

### Fixed

- Uploading a file again with the right delimiter returned the old, wrongly read version.
- A rule that compares a date with a text column looked at the first row only.
- `infinite − infinite` counted as a violation, and infinite values were dropped without a word.
- One code such as `007` turned a numeric column into text.
- The p-value of the label was adjusted together with the features.
- Identifiers with a few repeated values were not recognised.
- Contracts for very wide tables could not be drafted.
- A failed analysis was always shown as failed at the quality gate.
- The HTML report lacked parts of the Markdown report.
- Profiles were calculated again for every analysis when the label column was missing.
- Notifications and counts were up to 30 seconds behind after an analysis.
- On phones, the logo lost its colours when the menu opened.
- A worker that had lost its job could try to store a second result.
- `contracts.draft` in the SDK failed right after an upload instead of waiting for the profile.

### Changed

- Drift setting `alpha` has the default 0.01. New settings: `moved_*`, `class_ratio_*`, `relationship_*`.
- Policies have three new conditions, with the action *warn*: broken relations, placeholders and infinite values, possible label leakage.
- Database migration `0002`. Results of 1.0 stay readable and unchanged.

## 1.0.0 – 23 December 2026

First release: ingestion, profiles, contracts, drift, anomalies, score, quality gate, versions, lineage, reports, web application, REST API, Python SDK,
command line, GitHub Action and benchmarks.
