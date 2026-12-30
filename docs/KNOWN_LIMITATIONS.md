# Known limitations

## Analysis

- **Changes below the thresholds are not reported**, on purpose: less than 0.1 standard deviations, or fewer than 5% of the rows in another
  category. Lower the thresholds if such changes matter.
- **A recoded category can be too small to notice.** When a value already holds 95% of a column, recoding more rows to it moves few rows. In the
  [benchmark on real data](BENCHMARK_RESULTS.md#real-datasets) these are the changes that were missed.
- **Independent rows are assumed.** Time series, sessions and repeated measurements make the tests too eager.
- **Relations are compared in pairs**, for up to 40 columns and from 200 rows. A change that shows only in three columns together is not found, and
  neither is a relation that goes up and down again. Weak relations need thousands of rows.
- **Small data.** Below 50 usable values per side there is no drift decision. With a few hundred rows only large changes can be shown.
- **Free text, dates and identifiers** are profiled and can be validated, but are not compared for drift.
- **Anomaly methods miss plausible errors**, such as an age of 34 instead of 43. Placeholders are found when they lie at the edge of a column. A
  filler inside the normal range, such as 99 in a column that reaches 120, is not. Write a rule for those.
- **Label leakage** is checked one column at a time. Two columns that give the label away only together are not found, and a leak that is
  noisy (below 95%) is not either.
- **The label check finds scattered errors, not systematic ones.** When a whole group of rows is called by the wrong name, that is the pattern the
  models learn. In the public Seattle weather table a publisher later corrected 391 of 1,461 labels; the check tests itself on that table, sees that
  it cannot tell, and names nobody. A rule or a comparison with a trusted version finds such errors. See [LABEL_CHECK.md](LABEL_CHECK.md).
- **Personal data and typing errors** are hints from patterns and spelling. They are neither complete nor certain, and they do not replace a privacy check.
- **The score is a summary with chosen weights**, not a measured probability of anything. Read the findings.
- **Benchmarks inject artificial faults**, into synthetic data and into six public datasets. No claim is made about accuracy on your data.
- Drift does not say whether a model got worse. DataSentinel does not look at models.

## Files

- CSV and Parquet only. Nested Parquet columns are listed as unsupported and not analysed.
- Tested up to 2 million rows and 143 MB. The limits allow more; that range has not been measured.
- One analysis needs memory for whole columns. It does not spill to disk and does not run on several machines.
- There are no connectors to databases, warehouses or object stores.

## Product

- **Erasing works for whole datasets.** An owner can erase a dataset with all versions, files and analyses. Single rows or single versions cannot be
  erased. Copies in your backups and in downloaded reports stay. Files are deleted, not overwritten on the disk.
- **The repair script is a proposal.** It covers what the profile found. Read it and check the result before you use it.
- **No password reset by e-mail.** The server sends no e-mail. An owner who loses the password needs an administrator.
- **No notifications** outside the application, no scheduled checks. Use CI or cron with the command line.
- A project is a label for grouping and not a boundary for access. Access is decided per workspace.
- An account belongs to one workspace. No single sign-on and no second factor.
- Explanations are templates. No language model is involved.
- English only.

## Operation

- Not measured: many simultaneous users, very long operation, several API machines.
- Files live in a folder shared by API and workers. Object storage is not supported.
- The upgrade from 1.0 to 1.1 was carried out on one database with 130 stored versions. Larger installations were not tested. Take a backup first.
- Tested in Chrome only. An automatic check (axe, WCAG 2.2 AA) passes on every page, on desktop and phone. It covers only a part of accessibility; there was no
  test with a screen reader.
