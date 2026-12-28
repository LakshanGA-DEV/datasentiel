# Product specification

**DataSentinel** answers one question for developers and ML engineers: *is this dataset trustworthy enough to train, evaluate or serve a model?*

It ingests CSV and Parquet files, profiles them, validates them against a data contract, compares them with a reference version, looks for unusual records, scores quality on six dimensions and then returns a **PASS / WARNING / BLOCK** decision with the evidence behind it.

## Users

| User | What they need |
|---|---|
| ML engineer | Block a training run when its data breaks a contract or shifts materially |
| Data engineer | See which version, column and rows caused a problem |
| Reviewer | Trace a decision back to the exact file hash, contract, policy and configuration |

## Priorities

**P0 – essential**

- CSV and Parquet ingestion as untrusted input, hashing, malformed-row accounting
- Profiling, schema inference
- Contract engine with safe expressions
- Drift detection (PSI, KS, Wasserstein, JSD, chi-square, BH correction, practical-effect policy)
- Anomaly detection
- Quality score and quality gate
- Versioning, immutable analysis history
- REST API with authentication, PostgreSQL, migrations
- Web application for the full journey, with real results only
- Reports with template-based explanations

**P1 – production-grade**

- Redis-backed worker with crash recovery and timeouts
- Role enforcement, API keys, rate limiting, audit log
- Python SDK, CLI, GitHub Action
- Lineage graph and external references
- Fault-injection benchmark, baseline comparison, performance report
- End-to-end browser tests, Docker Compose, CI

**Added in 1.1**

- Broken relations between columns, placeholders, columns that give the label away, hints about personal data and typing errors
- History of a dataset over its versions
- Repair script, rules from findings, restoring what was archived, erasing for good
- Reports in plain words, first steps and a guide in the application

**P2 – later**

- LLM-written explanations behind a provider abstraction
- Connectors to warehouses and object stores
- Drift across more than two columns at once, streaming monitors, alert delivery (email, Slack)
- Several projects per workspace with separate permissions

P2 items are **not implemented**. They are listed here so that nobody mistakes them for features.

## Principles

1. An observation is not a violation. Outliers and drift are reported as observations; only contracts and policies produce violations.
2. Missing evidence is reported as missing evidence, never as a pass.
3. Nothing is truncated or repaired silently.
4. The same inputs and configuration always give the same decision.
