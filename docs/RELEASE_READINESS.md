# Release readiness

Version 1.0.0, 23 December 2026.

## A. What was implemented

Everything classified as essential (P0) and production-grade (P1) in the [product specification](PRODUCT_SPECIFICATION.md): ingestion, profiler,
contracts, drift, anomalies, score, gate, versions with immutable history, lineage, reports with explanations, REST API with accounts, roles and
keys, worker with recovery, web application, SDK, command line, GitHub Action, benchmarks and containers.

Not implemented: the P2 items (language-model explanations, connectors, drift across several columns, alerts, projects with their own rights) and
deleting data in the application.

## B. What works

| State | Parts |
|---|---|
| Verified end to end | Upload → profile → contract → comparison → drift → anomalies → gate → report, in a browser, through the API, the SDK, the command line and the GitHub Action. Restart without loss of data |
| Tested by automated tests | Every engine module, access rights, isolation of workspaces, immutability, crash, timeout, cancel, retry, Redis outage, exports |
| Partly verified | Keyboard use and accessibility (names, dialogs and search are tested; no complete audit). Dragging a file onto the page (the same code path is tested by selecting a file). Logs (unexpected exceptions could quote a value) |
| Not verified | Many simultaneous users, files above 143 MB, browsers other than Chrome, upgrades between releases, operation on several machines |
| Blocked | Nothing |

The requirements one by one: [REQUIREMENTS_TRACEABILITY.md](REQUIREMENTS_TRACEABILITY.md).

Two clean set-ups were carried out as documented: the containers on a fresh GitHub machine, and a fresh clone without containers by the
[developer guide](DEVELOPER_GUIDE.md).

## C. Test results

| Command | Passed | Failed | Skipped |
|---|---|---|---|
| `cd backend && pytest --cov=app --cov=datasentinel_engine` | 312 | 0 | 0 |
| `pytest sdk/tests` | 7 | 0 | 0 |
| `cd frontend && npm test` | 49 | 0 | 0 |
| `cd frontend && npm run e2e` | 10 | 0 | 0 |

Line coverage of the backend is 95%. `ruff`, `mypy --strict`, `eslint`, `tsc`, `alembic check`, `pip-audit` and `npm audit` report nothing. CI repeats
all of this on Python 3.12 and 3.13 for every push, and adds the containers and the GitHub Action.

## D. Statistical validation

- **Methods:** PSI with a noise floor, Kolmogorov-Smirnov, Wasserstein, Jensen-Shannon, chi-square, two-proportion test, Benjamini-Hochberg, Welch and
  Newcombe intervals, robust z, IQR, z-score, Isolation Forest. The statistics agree with SciPy and with published examples.
- **Experiment:** 4,200 synthetic datasets, nine kinds of faults and a mixture, two sizes, 100 seeds each, three baselines including Evidently.
- **False alarms:** 0.7% of clean datasets with 1,000 rows, none of 300 with 10,000 rows. One uncorrected test per column: 34% and 38%.
- **Recall:** 100% for seven of nine fault types. 73% to 88% for categorical shift and class imbalance, where many injected changes are weak.
- **Reproduced:** 80 of the datasets, chosen at random, were run again and gave identical decisions and scores.
- **Limits:** one synthetic generator, written by the author of the detectors. Nothing is claimed about real data.

Details: [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md).

## E. Performance

Two cores, 13 columns, complete analysis: 10,000 rows in 0.4 s, 200,000 in 4.4 s, 2,000,000 (143 MB) in 47 s with a peak of 1.1 GB. Time grows almost
linearly. Larger files and concurrent users were not measured. Details: [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

## F. Security

One high and one medium finding of the review were fixed, both about uploads. No critical or high finding is open. Three low ones are documented.
It was a review by the author, not an independent penetration test. Details: [SECURITY_REVIEW.md](SECURITY_REVIEW.md).

## G. Outstanding work

1. Deleting data for privacy requests. Today this is a manual job for an administrator.
2. A load test and a trial with real datasets.
3. A complete accessibility audit and tests in Firefox and Safari.
4. An independent security review before exposing the server to the internet.
5. Password reset, which needs e-mail.

## H. Release decision

**RELEASE CANDIDATE — READY FOR REVIEW.**

It is ready to be tried and reviewed. It is **not** approved for production: points 2 and 4 above are missing for that.

---

## Final audit

Questions asked with the intention of finding faults, and what was found.

| # | Question | Answer |
|---|---|---|
| 1 | Is the statistics correct? | Agrees with SciPy, published examples and simulation. |
| 2 | Can clean data raise a false alarm? | Yes: 0.7% at 1,000 rows, about 2% to 5% below 500. **The audit found a defect here:** at 100 rows half of the clean datasets raised an alarm, because a large difference counted even when chance explained it, and identifiers were not recognised. Fixed, with tests, and measured again on new seeds. |
| 3 | Can broken data get PASS? | Yes, when the change is weak: 15% to 27% of the categorical shifts and 12% to 20% of the changes in class balance. Never in 1,400 datasets with missing values, duplicates, numeric changes, new categories, schema changes or invalid values. Without a reference, drift is not checked; the decision says so, and since this audit the command line and the reports say it too. |
| 4 | Are thresholds justified and configurable? | They are conventions and are described as such. All can be changed. |
| 5 | Are small datasets handled? | Below 50 values the answer is "insufficient evidence". See question 2. |
| 6 | Is missing evidence kept apart from evidence? | Yes, in drift classes, in the score and in the gate. |
| 7 | Can versions be reproduced? | The original file is kept with its hash. |
| 8 | Can a decision be traced? | To file hash, contract version, policy version, settings and engine version. |
| 9 | Do background jobs recover? | Tested by killing processes and workers. |
| 10 | Are uploads handled safely? | **The audit found a defect here:** strangers could fill the disk. Fixed. |
| 11 | Are access rights enforced? | A test walks through every route of the published API. |
| 12 | Does the SDK work? | Tested against the real server, and used by the Action. |
| 13 | Does the GitHub Action run? | It runs in this repository's CI with all three outcomes. |
| 14 | Can the benchmark be reproduced? | Yes, see D. |
| 15 | Does the interface show real results? | Every number comes from the API. |
| 16 | Is anything faked or dead? | Search for mocks, placeholders and empty handlers found nothing. The audit found two settings that existed only in the API or in the code: anomaly thresholds, now in the interface, and the size of the parsing blocks, now configurable. |
| 17 | Do the documented steps work? | Executed as described above. |

### Findings

| Severity | Finding | State |
|---|---|---|
| High | Uploads were stored before the caller was checked | Fixed |
| High | Chance differences in small samples were reported as drift | Fixed |
| Medium | No limit on files parsed at the same time | Fixed |
| Medium | A PASS without a drift check was easy to misread on the command line | Fixed |
| Medium | Anomaly settings missing in the interface | Fixed |
| Medium | The lineage graph was cut off and too small to read | Fixed |
| Medium | The anomaly page scrolled sideways on phones | Fixed |
| Medium | Data cannot be deleted in the application | Open, documented |
| Low | No Content-Security-Policy; block size fixed in code | Fixed |
| Low | Shared per-address login limit behind the web server; registration reveals known addresses; unexpected exceptions could quote a value in the log | Open, documented |
