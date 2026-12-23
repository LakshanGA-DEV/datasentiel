# Known limitations

## Analysis

- **Weak categorical changes are missed.** With default thresholds about a fifth of the weak changes in categories and class balance were not
  reported in the [benchmark](BENCHMARK_RESULTS.md). Lower `psi_potential` if they matter.
- **Independent rows are assumed.** Time series, sessions and repeated measurements make the tests too eager.
- **One column at a time.** A change in the relation between columns is not detected, except as far as Isolation Forest flags single rows.
- **Small data.** Below 50 usable values per side there is no drift decision. With a few hundred rows only large changes can be shown.
- **Free text, dates and identifiers** are profiled and can be validated, but are not compared for drift.
- **Anomaly methods miss plausible errors**, such as −1 for an unknown age. Write a rule for those.
- **The score is a summary with chosen weights**, not a measured probability of anything. Read the findings.
- **Benchmarks use synthetic data** from one generator. No claim is made about accuracy on real data.
- Drift does not say whether a model got worse. DataSentinel does not look at models.

## Files

- CSV and Parquet only. Nested Parquet columns are listed as unsupported and not analysed.
- Tested up to 2 million rows and 143 MB. The limits allow more; that range has not been measured.
- One analysis needs memory for whole columns. It does not spill to disk and does not run on several machines.
- There are no connectors to databases, warehouses or object stores.

## Product

- **Data cannot be deleted in the application.** Archiving hides a dataset, but its files and history stay, because history is immutable by
  design. Erasing data, for example for a privacy request, is a manual job for the administrator of database and storage. Do not upload
  personal data that you may have to erase.
- **No password reset by e-mail.** The server sends no e-mail. An owner who loses the password needs an administrator.
- **No notifications** outside the application, no scheduled checks. Use CI or cron with the command line.
- A project is a label for grouping and not a boundary for access. Access is decided per workspace.
- An account belongs to one workspace. No single sign-on and no second factor.
- Explanations are templates. No language model is involved.
- English only.

## Operation

- Not measured: many simultaneous users, very long operation, several API machines.
- Files live in a folder shared by API and workers. Object storage is not supported.
- There has been one release, so upgrades between versions are untested.
- Tested in Chrome only. No formal accessibility audit.
