# DataSentinel

**Is this dataset good enough to train a model on?** DataSentinel checks CSV and Parquet files before they reach a training job and
answers **PASS**, **WARNING** or **BLOCK**, with the evidence behind the answer.

[![CI](https://github.com/LakshanGA-DEV/datasentiel/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/datasentiel/actions/workflows/ci.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)

**[See it in action](#screenshots)**: every feature in pictures, step by step.

![Command Center](docs/screenshots/command-center.jpg)

## Landing page

Open `/landing.html` in the running app. Everything on it moves and can be tried out.

![DataSentinel landing page](docs/screenshots/landing-page.webp)

<details>
<summary>On a phone</summary>

<img src="docs/screenshots/landing-page-phone.webp" alt="DataSentinel landing page on a phone" width="300">

</details>

## Why I built it

Models rarely fail because the code broke. They fail because a column changed its unit, a join put values on the wrong rows, or a new category
appeared, and nobody noticed. The training still runs, the metrics look fine, and the problem shows weeks later.

DataSentinel keeps every version of a dataset, compares it with the one you trusted, checks it against the rules you wrote down, and stops the
release when it should. It says what it found, how sure it is and where to start. What it could not check is shown as unchecked, not as fine.

## What it does

- **Reads files as untrusted input.** Damaged rows, unreadable values and wrong formats are counted and reported, never repaired in silence.
- **Profiles** every column: types, gaps, distributions, outliers, spelling variants, duplicates, class balance, hints about personal data.
- **Finds placeholders.** −1, −999, 99999, `?` or 1900-01-01 look like data and mean "missing". They are recognised by habit and position.
- **Finds columns that give the label away**, by letting each one predict it alone on rows it has not seen.
- **Validates against data contracts** with thirteen kinds of rules, versioned, editable in the browser or as YAML in your repository. One click
  turns a finding into a rule.
- **Compares row by row with a version you trust**, so that a label that moved to another row is found although every value is allowed.
- **Finds labels that are probably wrong**, on request, and tests itself on your data first to say [how far to trust the answer](docs/LABEL_CHECK.md).
- **Keeps labels as they are written** when you ask for it: a label `None`, `007` or `1.0` stays text. Allowed values are compared by meaning, so `1.0` and `1` agree.
- **Detects drift** with PSI, Kolmogorov-Smirnov, Wasserstein, Jensen-Shannon and chi-square. A feature drifts only when the change is
  statistically detectable after correction for many columns *and* large enough to matter.
- **Finds broken relations.** After a wrong join every column looks unchanged. DataSentinel also compares how pairs of columns go together.
- **Finds unusual rows** with robust z-scores, IQR fences, z-scores and Isolation Forest, and keeps "unusual" apart from "wrong".
- **Scores quality** on six dimensions with visible formulas. Without evidence there is no score, not a perfect one.
- **Decides** with a policy that you control, explains the decision in plain words, and records the exact file, contract, policy and settings.
  Finished analyses cannot be changed.
- **Writes a repair script** in pandas for what it found. You read it and run it. The server never changes your data.
- **Follows a dataset over time**, version by version and column by column.
- **Lets you clean up:** archive, restore, or erase a dataset for good with a record of it.
- **Fits into your workflow:** web application, REST API, Python SDK, command line and a GitHub Action.

## Screenshots

Every feature, step by step. Everything in the pictures is a real result on the sample files. The customer records are synthetic, and versions 3 to 5 got
their problems on purpose. The scenery is drawn by [a script](scripts/scene/render.py).

### 1. Start

Create a workspace and load the samples, or upload your own file.

| | |
|---|---|
| ![Sign in, or create a workspace](docs/screenshots/sign-in.jpg) **Sign in, or create a workspace** | ![An empty workspace tells you how to begin](docs/screenshots/start.jpg) **An empty workspace tells you how to begin** |
| ![Upload a file, with a preview before anything is stored](docs/screenshots/upload.jpg) **Upload a file, with a preview before anything is stored** | ![First steps, ticked off as you go](docs/screenshots/first-steps.jpg) **First steps, ticked off as you go** |
| ![A guide that explains every step, word and number](docs/screenshots/guide.jpg) **A guide that explains every step, word and number** | ![Search with ⌘K or Ctrl K](docs/screenshots/search.jpg) **Search with ⌘K or Ctrl K** |
| ![Notifications when a run needs attention](docs/screenshots/notifications.jpg) **Notifications when a run needs attention** |  |

### 2. Know your data

Every file becomes a version with its own hash. The profile appears by itself.

| | |
|---|---|
| ![All datasets with their newest decision](docs/screenshots/datasets.jpg) **All datasets with their newest decision** | ![One dataset: quality, contents, rows and release settings](docs/screenshots/dataset.jpg) **One dataset: quality, contents, rows and release settings** |
| ![Every column with its distribution and statistics](docs/screenshots/profiling.jpg) **Every column with its distribution and statistics** | ![What stands out, as observations and not as verdicts](docs/screenshots/observations.jpg) **What stands out, as observations and not as verdicts** |
| ![A placeholder is named: −1 is no age](docs/screenshots/placeholders.jpg) **A placeholder is named: −1 is no age** | ![How strongly each pair of columns goes together](docs/screenshots/relations.jpg) **How strongly each pair of columns goes together** |
| ![A column that already knows the answer](docs/screenshots/leakage.jpg) **A column that already knows the answer** | ![The schema of each version](docs/screenshots/schema.jpg) **The schema of each version** |
| ![All versions, none of them ever overwritten](docs/screenshots/versions.jpg) **All versions, none of them ever overwritten** | ![Quality, size, gaps and one column over all versions](docs/screenshots/history.jpg) **Quality, size, gaps and one column over all versions** |
| ![Where a version came from and which models use it](docs/screenshots/lineage.jpg) **Where a version came from and which models use it** |  |

### 3. Write down what is valid

Draft a contract from data you trust, then review it. Each edit is a new version.

| | |
|---|---|
| ![All contracts](docs/screenshots/contracts.jpg) **All contracts** | ![The editor, here with a rule across two columns](docs/screenshots/contract-editor.jpg) **The editor, here with a rule across two columns** |
| ![From a finding to a rule in one click](docs/screenshots/make-a-rule.jpg) **From a finding to a rule in one click** | ![The same contract as a file for your repository](docs/screenshots/contract-file.jpg) **The same contract as a file for your repository** |

### 4. Compare and look for problems

Each result separates what is detectable from what is large enough to matter.

| | |
|---|---|
| ![Start an analysis](docs/screenshots/new-analysis.jpg) **Start an analysis** | ![Drift, feature by feature](docs/screenshots/drift.jpg) **Drift, feature by feature** |
| ![A new category took 23% of the rows](docs/screenshots/drift-categories.jpg) **A new category took 23% of the rows** | ![Every column looks fine, but two relations are broken](docs/screenshots/broken-relations.jpg) **Every column looks fine, but two relations are broken** |
| ![All thresholds can be changed](docs/screenshots/drift-settings.jpg) **All thresholds can be changed** | ![Unusual rows, and why each one is unusual](docs/screenshots/anomalies.jpg) **Unusual rows, and why each one is unusual** |
| ![Five methods with adjustable limits](docs/screenshots/anomaly-methods.jpg) **Five methods with adjustable limits** | ![Labels that are probably wrong, and how far to trust that](docs/screenshots/label-check.jpg) **Labels that are probably wrong, and how far to trust that** |

### 5. Decide

The policy turns the evidence into a decision. The report says what to do first.

| | |
|---|---|
| ![Pass](docs/screenshots/report-pass.jpg) **Pass** | ![Warning, with explanations and next steps](docs/screenshots/report-warning.jpg) **Warning, with explanations and next steps** |
| ![Block](docs/screenshots/report-block.jpg) **Block** | ![Every failed rule with rows and advice](docs/screenshots/contract-results.jpg) **Every failed rule with rows and advice** |
| ![What the decision rests on: file, contract, policy and settings](docs/screenshots/provenance.jpg) **What the decision rests on: file, contract, policy and settings** | ![The report as HTML, Markdown or JSON](docs/screenshots/report-html.jpg) **The report as HTML, Markdown or JSON** |
| ![One changed label among 1,461 rows is found and blocked](docs/screenshots/trusted-rows.jpg) **One changed label among 1,461 rows is found and blocked** | ![Columns that are kept exactly as written](docs/screenshots/keep-as-text.jpg) **Columns that are kept exactly as written** |
| ![You decide what blocks and what only warns](docs/screenshots/policies.jpg) **You decide what blocks and what only warns** | ![All decisions so far](docs/screenshots/reports.jpg) **All decisions so far** |

### 6. Repair and clean up

DataSentinel proposes and you decide.

| | |
|---|---|
| ![A pandas script that repairs what was found](docs/screenshots/repair-script.jpg) **A pandas script that repairs what was found** | ![Archived datasets can come back](docs/screenshots/archived.jpg) **Archived datasets can come back** |
| ![Erase for good, after typing the name](docs/screenshots/erase.jpg) **Erase for good, after typing the name** |  |

### 7. Connect your pipeline

The same checks from Python, a terminal or CI.

| | |
|---|---|
| ![Four ways to connect](docs/screenshots/integrations.jpg) **Four ways to connect** | ![Python SDK](docs/screenshots/developer.jpg) **Python SDK** |
| ![Command line, with exit codes made for scripts](docs/screenshots/developer-cli.jpg) **Command line, with exit codes made for scripts** | ![GitHub Action that stops a pull request with bad data](docs/screenshots/github-action.jpg) **GitHub Action that stops a pull request with bad data** |
| ![API keys with roles, revoked in one click](docs/screenshots/api-keys.jpg) **API keys with roles, revoked in one click** | ![Every endpoint](docs/screenshots/api-reference.jpg) **Every endpoint** |
| ![Interactive API reference, also without internet](docs/screenshots/api-docs.jpg) **Interactive API reference, also without internet** |  |

### 8. Work together

Viewers read, editors analyse, owners manage people.

| | |
|---|---|
| ![Members and their roles](docs/screenshots/members.jpg) **Members and their roles** | ![Who did what and when](docs/screenshots/audit-log.jpg) **Who did what and when** |
| ![Your account](docs/screenshots/settings.jpg) **Your account** |  |

### On a phone

| | | | |
|---|---|---|---|
| ![Home](docs/screenshots/phone-home.jpg) **Home** | ![Menu](docs/screenshots/phone-menu.jpg) **Menu** | ![Report](docs/screenshots/phone-report.jpg) **Report** | ![Drift](docs/screenshots/phone-drift.jpg) **Drift** |

## Quick start

You need Docker with Compose.

```bash
git clone https://github.com/LakshanGA-DEV/datasentiel.git
cd datasentiel
cp .env.example .env
# put a password into .env, for example the output of: openssl rand -hex 24
docker compose up --build --wait
```

Open http://localhost:3000, create a workspace and press **Load sample datasets**. The sample customer table has five versions: a trusted
one, a healthy one, a drifted one, a broken one, and one where every column looks fine but values sit on the wrong rows.

Without Docker: see the [developer guide](docs/DEVELOPER_GUIDE.md).

## Example: stop a training run

Create an API key under *Developer Toolkit → API keys*, then:

```bash
pip install ./sdk
export DATASENTINEL_URL=http://localhost:3000
export DATASENTINEL_API_KEY=<your key>

datasentinel contract-push examples/ci/customers.contract.yaml
datasentinel upload sample_data/customers_v1_reference.csv --name customers --target churned
datasentinel gate customers --file sample_data/customers_v4_broken.csv --contract customers_ci --reference 1
echo $?   # 1: blocked
```

In Python:

```python
from datasentinel import DataSentinel

client = DataSentinel()
dataset = client.datasets.upload("train.csv", "customers")
decision = client.quality_gate(dataset.id)
if decision.status == "BLOCK":
    raise SystemExit("\n".join(f.message for f in decision.blocking))
```

In GitHub Actions: copy [`examples/ci/dataset-gate.yml`](examples/ci/dataset-gate.yml).

## How it is built

```mermaid
flowchart LR
  UI[Web app] --> API
  CLI[CLI and GitHub Action] --> SDK[Python SDK] --> API
  API[FastAPI] --> PG[(PostgreSQL)]
  API -- wake up --> R[(Redis)] --> W[Worker]
  W --> E[Analysis engine]
  W --> PG
  API --> F[(Files)]
  W --> F
```

| Part | Technology |
|---|---|
| Analysis engine | Python, pandas, NumPy, SciPy, scikit-learn, PyArrow |
| API and worker | FastAPI, SQLAlchemy, Alembic, PostgreSQL, Redis |
| Web application | Next.js, React, TypeScript, Tailwind CSS, Recharts, React Flow |
| Delivery | Docker Compose, GitHub Actions |

The engine knows nothing about web or database. PostgreSQL holds the job queue, and Redis only wakes the worker, so no job is lost when Redis
is. More in [System architecture](docs/SYSTEM_ARCHITECTURE.md) and [Architectural decisions](docs/ARCHITECTURAL_DECISIONS.md).

## Does it work?

I tested release 1.0 and release 1.1 on the same new files, with all settings at their defaults: 4,600 synthetic datasets, most of them with a known fault, and
1,400 comparisons on six real public datasets into which I put faults.

| | 1.0 | 1.1 |
|---|---|---|
| All nine kinds of faults that both look for, F1 | 0.970 | **0.995** |
| Categorical shifts found, 1,000 / 10,000 rows | 80% / 83% | **100% / 100%** |
| Changes in class balance found, 1,000 / 10,000 rows | 77% / 84% | **100% / 100%** |
| Rows with a placeholder found | 29% | **100%** |
| Ordinary rows wrongly called unusual | 1.5% | **0.2%** |
| Broken relations found, 1,000 / 10,000 rows | not checked | **89% / 100%** |
| Columns that give the label away found | not checked | **99% / 100%** |
| Clean datasets with a false drift alarm, 1,000 / 10,000 rows | 2.3% / 0% | **1.7% / 0%** |
| Faults found in real datasets, without broken relations | 86% | **97%** |
| Broken relations found in real datasets | not checked | **100%** |
| False alarms in 300 clean real comparisons | 0 | 1 |

For comparison: one test per column at p < 0.05 raises a false alarm on 38% of the clean datasets, and Evidently's defaults do on 73% with 1,000 rows and on none with
10,000. The weak spots are recoded categories in real data (81% found) and weak relations in small files. All numbers, intervals and weaknesses are in the
[benchmark results](docs/BENCHMARK_RESULTS.md), and [how they were made](docs/BENCHMARK_METHODOLOGY.md) is described too. I injected the faults myself, so
this says little about accuracy on your data.

Speed of a complete analysis with 13 columns on two cores: 10,000 rows: 0.8 s, 292 MB · 200,000 rows: 6.9 s, 442 MB · 2,000,000 rows: 68 s, 1,152 MB
([performance report](docs/PERFORMANCE_REPORT.md)).

```bash
python -m benchmarks.detection --quick     # one minute; without --quick about 50
python -m benchmarks.real_data --quick     # downloads about 60 MB once
python -m benchmarks.labels --quick        # four of the 19 datasets of the label check
python -m benchmarks.performance --quick
```

## Tests

```bash
cd backend && pytest          # engine and API, needs PostgreSQL and Redis
pytest sdk/tests              # SDK and command line, from the repository root
cd frontend && npm test       # components
cd frontend && npm run e2e    # the whole journey in a browser, against a running stack
```

CI runs all of them, starts the containers on a clean machine and checks that the GitHub Action passes good data and stops bad data. The
statistics are compared with SciPy and with published examples, and every page is checked for accessibility with axe. See the [testing strategy](docs/TESTING_STRATEGY.md).

## Limits you should know

- Weak relations between columns need more than 1,000 rows to be noticed, and a category that already fills most of a column can grow unnoticed.
- The thresholds are conventions. Small changes below them are not reported, on purpose.
- Rows are assumed to be independent. For time series the tests are too eager.
- Relations are compared in pairs. A change that shows only in three columns together is not seen.
- Files only. There are no connectors to databases or object stores.
- No e-mail, so no password reset and no alerts.

The full list is in [Known limitations](docs/KNOWN_LIMITATIONS.md).

## Part of a workflow

[DataTrail](https://github.com/LakshanGA-DEV/Datatrail) uses DataSentinel as the gate between finding a dataset and testing an agent on it, and traces failures back
to the exact row and version.

## Roadmap

Not built yet, in the order I plan to look at them:

1. Alerts by e-mail and webhook, scheduled checks
2. Connectors for PostgreSQL and S3-compatible storage
3. Time series: seasons and trends as something normal
4. Drift across more than two columns at once
5. Projects with their own access rights

What changed in each release: [Changelog](CHANGELOG.md).

## Documentation

| Use | Understand | Operate | Judge |
|---|---|---|---|
| [Data contracts](docs/DATA_CONTRACTS.md) | [Product specification](docs/PRODUCT_SPECIFICATION.md) | [Deployment guide](docs/DEPLOYMENT_GUIDE.md) | [Benchmark results](docs/BENCHMARK_RESULTS.md) |
| [API reference](docs/API_REFERENCE.md) | [System architecture](docs/SYSTEM_ARCHITECTURE.md) | [Developer guide](docs/DEVELOPER_GUIDE.md) | [Benchmark methodology](docs/BENCHMARK_METHODOLOGY.md) |
| [Quality scoring and gate](docs/QUALITY_SCORING.md) | [Database schema](docs/DATABASE_SCHEMA.md) | [Security review](docs/SECURITY_REVIEW.md) | [Performance report](docs/PERFORMANCE_REPORT.md) |
| [Drift detection](docs/DRIFT_DETECTION.md) | [Statistical methodology](docs/STATISTICAL_METHODOLOGY.md) | [Testing strategy](docs/TESTING_STRATEGY.md) | [Release readiness](docs/RELEASE_READINESS.md) |
| [Anomaly detection](docs/ANOMALY_DETECTION.md), [label check](docs/LABEL_CHECK.md) | [Architectural decisions](docs/ARCHITECTURAL_DECISIONS.md) | [Known limitations](docs/KNOWN_LIMITATIONS.md) | [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md) |

## Licence

[MIT](LICENSE)
