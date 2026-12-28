# Requirements traceability

Status is one of PASS, PARTIAL, FAIL, NOT IMPLEMENTED, BLOCKED. **PASS means that it was executed and observed**, by an automated test, a
benchmark or a run of the documented steps. Reading the code is not enough.

Short names for the evidence:

| Name | Is |
|---|---|
| E | `backend/tests/engine` |
| A | `backend/tests/api`, against real PostgreSQL and Redis |
| S | `sdk/tests` |
| C | `frontend/tests` |
| J | `frontend/e2e/journey.spec.ts`, in Chrome |
| L | `frontend/e2e/layout.spec.ts`, desktop and phone |
| CI | the `stack` job: containers on a clean machine, GitHub Action, browser tests, restart |
| B | [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) |
| P | [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md) |

Implementation paths are relative to `backend/` unless they start with another top folder.

## Acceptance criteria

| Area | Implementation | Tests | Evidence | Status |
|---|---|---|---|---|
| Frontend and backend run | `docker-compose.yml`, both Dockerfiles | J, L | CI; also a fresh clone set up by the developer guide | PASS |
| CSV and Parquet uploads | `datasentinel_engine/ingestion`, `app/services/datasets.py` | E `test_ingestion`, A | J, CI | PASS |
| Profiling | `datasentinel_engine/profiling.py` | E `test_profiling` | J | PASS |
| Contracts | `datasentinel_engine/contracts` | E `test_contracts`, A `test_documents` | J, CI, B | PASS |
| Drift, numeric and categorical | `datasentinel_engine/drift` | E `test_drift`, `test_metrics` | B, J, CI | PASS |
| Anomalies | `datasentinel_engine/anomaly.py` | E `test_quality` | B, J | PASS |
| Scoring | `datasentinel_engine/scoring.py` | E `test_quality` | J | PASS |
| PASS / WARNING / BLOCK | `datasentinel_engine/gate.py` | E `test_quality`, A `test_full_journey` | CI checks all three outcomes | PASS |
| Versions and hashes persist | `app/models.py`, `app/services/datasets.py` | A `test_versions_and_jobs` | CI restart step | PASS |
| Lineage | `app/services/lineage.py`, `frontend/…/lineage.tsx` | A `test_lineage_graph`, C | L, screenshot | PASS |
| Reports | `datasentinel_engine/report.py`, `explain.py` | E `test_quality`, A | J, CI job summary | PASS |
| API | `app/routers` | A | CI | PASS |
| SDK | `sdk/datasentinel` | S | CI, `examples/python/train_with_gate.py` | PASS |
| CLI | `sdk/datasentinel/cli.py` | S `test_cli_journey`, `test_cli_failures` | CI | PASS |
| GitHub Actions | `.github/actions/quality-gate` | – | CI passes good data, stops bad data | PASS |
| Benchmarks | `benchmarks` | – | B, P, raw results in `benchmarks/results` | PASS |
| Tests pass | – | all | [RELEASE_READINESS.md](RELEASE_READINESS.md) | PASS |
| Security checks | `app/security.py`, `app/main.py` | A `test_security` | [SECURITY_REVIEW.md](SECURITY_REVIEW.md) | PASS |
| Documentation | `README.md`, `docs` | – | Install steps executed on two clean set-ups | PASS |

## Module A: ingestion

| Requirement | Where | Tests | Status |
|---|---|---|---|
| Extension and real format checked | `ingestion/service.py` | E, A `test_bad_uploads_leave_nothing_behind` | PASS |
| Configurable size limits | `app/config.py`, `app/main.py`, `app/storage.py` | A `test_upload_size_limit` | PASS |
| Encoding, malformed rows, empty files, duplicate column names | `ingestion/service.py` | E `test_ingestion` | PASS |
| Large files through configurable chunks | CSV is parsed in blocks (`DS_PARSE_BLOCK_MB`), Parquet in row groups | E `test_ingestion` | PASS, up to 2 million rows (P) |
| Hash, metadata, timestamps | `app/storage.py`, `app/models.py` | A `test_versions_and_deduplication` | PASS |
| Clear messages | `errors.py` | A, J `a rejected file explains itself` | PASS |
| Nothing executed, no pickle | signature check | A `test_bad_uploads_leave_nothing_behind` | PASS |
| Sample datasets | `sample_data` | A `test_samples_are_real_datasets` | PASS |

## Module B: profiler

| Requirement | Tests | Status |
|---|---|---|
| All listed numeric, categorical and dataset statistics | E `test_profiling` | PASS |
| Outliers and high cardinality are observations, not violations | E `test_profiling` | PASS |
| Unexpected categories with a reference or contract | E `test_drift`, `test_contracts` | PASS |
| Interactive report | J, C | PASS |

## Module C: contracts

| Requirement | Tests | Status |
|---|---|---|
| Twelve rule types including freshness, keys and expressions | E `test_contracts` | PASS |
| Id, description, column, actual, expected, severity, status, evidence, advice for each rule | E, C | PASS |
| Five severities | E | PASS |
| Define, save, edit, reuse | A `test_contract_life_cycle`, J `edit a contract and a policy` | PASS |
| No arbitrary Python | E `test_contracts` | PASS |

## Module D: drift

| Requirement | Tests | Status |
|---|---|---|
| PSI, KS, Wasserstein, Jensen-Shannon, chi-square | E `test_metrics`, compared with SciPy | PASS |
| Missing, constant, small, unequal, mismatched schemas, zero counts | E `test_drift` | PASS |
| Unseen categories | E `test_unseen_and_vanished_categories`, B | PASS |
| Limits of each test explained, intervals shown | E, L | PASS |
| Configurable thresholds, described as conventions | E, J `compare two versions with custom thresholds` | PASS |
| Benjamini-Hochberg | E `test_multiple_testing_correction_controls_false_alarms` | PASS |
| Significant is not the same as relevant | E `test_detectable_but_tiny_change_is_not_an_alert`, B | PASS |
| Four classes including insufficient evidence | E `test_small_samples_are_insufficient_evidence` | PASS |
| Schema, feature, label and missingness drift apart | E `test_label_shift_is_kept_apart_from_features`, B | PASS |
| No claim of concept drift | text review | PASS |
| Distribution charts, sizes, severity, explanation, next steps | C, J | PASS |

## Module E: anomalies

| Requirement | Tests | Status |
|---|---|---|
| Isolation Forest, robust z, IQR, z-score where suitable, on a scale that fits the column | E `test_quality`, `test_hidden_problems` | PASS |
| Method, feature, score and rows shown | C, J | PASS |
| Adjustable settings | J `look for anomalies with chosen methods and thresholds` | PASS |
| Comparison with contract violations | E `test_quality` | PASS |

## Modules F and G: score and gate

| Requirement | Tests | Status |
|---|---|---|
| Six dimensions, explicit formulas, configurable weights, contributions shown | E `test_quality`, C | PASS |
| Critical violations stay visible beside a high score | E `test_quality` | PASS |
| Deterministic | A `test_same_request_gives_the_same_decision` | PASS |
| Configurable policies | A `test_policies`, J | PASS |
| Machine-readable decision with all listed fields | A `test_full_journey`, S | PASS |
| Drift blocks only if the policy says so | E `test_quality` | PASS |

## Modules H and I: history and explanations

| Requirement | Tests | Status |
|---|---|---|
| Identity, hash, fingerprint, parent, results, contract version, settings | A `test_versions_and_jobs`, `test_lineage_graph` | PASS |
| Completed analyses cannot change | A `test_history_is_immutable_in_the_database` | PASS |
| Old analyses keep their contract version | A `test_old_analyses_keep_their_contract_version` | PASS |
| Explanations from results only, facts apart from possible causes | E `test_quality` | PASS |
| Works without a language model | nothing in the code calls one | PASS |
| Optional language model behind an interface | – | NOT IMPLEMENTED (optional) |

## Interface

| Requirement | Evidence | Status |
|---|---|---|
| Ten pages, plus contracts, integrations, guide and settings | L opens each with real data | PASS |
| Upload by drag, preview, progress | J (file selection), C. Dragging itself is not automated | PARTIAL |
| Loading, empty, error states, dialogs, tooltips | C, J | PASS |
| Desktop and phone | L on both sizes | PASS |
| No unnamed controls, no finding of axe (WCAG 2.2 AA) | L, on every page and both sizes | PASS |
| Keyboard | Built on Radix; dialog and search tested in J. No complete audit | PARTIAL |
| Reduced motion | screenshots are taken in this mode | PASS |
| One design system, landscape, plum and violet palette | `frontend/src/app/globals.css`, `frontend/src/components/ui`; [screenshots](screenshots) | PASS |
| No invented data | every number comes from the API; an empty workspace shows empty states | PASS |

## Added in 1.1

| Feature | Where | Tests | Status |
|---|---|---|---|
| Broken relations between columns | `datasentinel_engine/relationships.py`, `drift/detector.py` | E `test_hidden_problems`, C, B | PASS |
| Placeholders | `datasentinel_engine/placeholders.py` | E `test_hidden_problems`, J, B | PASS |
| Columns that give the label away | `datasentinel_engine/leakage.py` | E `test_hidden_problems`, B | PASS |
| Repair script | `datasentinel_engine/cleaning.py` | E `test_cleaning` runs the scripts, C, J, S | PASS |
| History over versions | `app/services/history.py` | A `test_life_cycle`, J, S | PASS |
| Rules from findings | `app/routers/documents.py`, `frontend/…/rules.tsx` | A `test_life_cycle`, C, J | PASS |
| Archive, restore, erase | `app/services/erasure.py` | A `test_life_cycle`, C, J, S | PASS |
| Plain words, first steps, guide | `explain.py`, `frontend/src/app/(app)` | E `test_quality`, C, J, L | PASS |
| API reference without other hosts | `app/static/swagger-ui` | A `test_api_reference_loads_nothing_from_other_hosts`, J | PASS |

## API, reliability, security

| Requirement | Tests | Status |
|---|---|---|
| Authentication, validation, pagination, status codes, one error format, version, OpenAPI | A | PASS |
| Interrupted jobs recover, time out, can be cancelled and retried | A `test_versions_and_jobs` | PASS |
| Works without Redis | A `test_jobs_survive_without_redis` | PASS |
| Failed uploads leave nothing behind | A | PASS |
| Reason of a failure is visible | A `test_missing_file_is_a_clear_failure` | PASS |
| Health checks | A `test_health`, CI | PASS |
| Migrations match the models | `alembic check` in CI | PASS |
| Security list | [SECURITY_REVIEW.md](SECURITY_REVIEW.md) | PASS |
| Structured logs without data | review and `app/logs.py`; unexpected exceptions could quote a value | PARTIAL |

## Experiments

| Requirement | Evidence | Status |
|---|---|---|
| Thirteen kinds of datasets with ground truth, and faults in six real datasets | `benchmarks/generator.py`, `benchmarks/real_data.py`, B | PASS |
| Precision, recall, F1, false and true positive rate per fault, intervals, areas under curves | B | PASS |
| Processing time per fault type, memory | B, P | PASS |
| Several seeds, raw results, environment | 4,600 datasets, `benchmarks/results` | PASS |
| Fair comparison with an established tool | Evidently 0.7.23 with its defaults, B | PASS |
| Small, medium, large; time, memory, throughput, scaling | P | PASS |
| Many users at once | – | NOT IMPLEMENTED (not measured) |

## Not implemented by decision

Connectors, drift across more than two columns at once, alerts, projects with their own rights. They were
classified as later work in the [product specification](PRODUCT_SPECIFICATION.md) or are listed in the
[known limitations](KNOWN_LIMITATIONS.md).
