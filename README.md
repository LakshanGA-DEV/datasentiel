# DataSentinel

**Is this dataset good enough to train a model on?** DataSentinel checks CSV and Parquet files before they reach a training job and
answers **PASS**, **WARNING** or **BLOCK**, with the evidence behind the answer.

[![CI](https://github.com/LakshanGA-DEV/datasentiel/actions/workflows/ci.yml/badge.svg)](https://github.com/LakshanGA-DEV/datasentiel/actions/workflows/ci.yml)

**[See it in action](#screenshots)**: screenshots of the main pages.

![Command Center](docs/screenshots/command-center.jpg)

Models rarely fail because the code broke. They fail because a column changed its unit, a join duplicated rows, or a new category
appeared, and nobody noticed. DataSentinel keeps every version of a dataset, compares it with the one you trusted, checks it against the
rules you wrote down, and stops the release when it should.

## What it does

- **Reads files as untrusted input.** Damaged rows, unreadable values and wrong formats are counted and reported, never repaired in silence.
- **Profiles** every column: types, gaps, distributions, outliers, spelling variants, duplicates, class balance.
- **Validates against data contracts** with twelve kinds of rules, versioned, editable in the browser or as YAML in your repository.
- **Detects drift** with PSI, Kolmogorov-Smirnov, Wasserstein, Jensen-Shannon and chi-square. A feature drifts only when the change is
  statistically detectable after correction for many columns *and* large enough to matter.
- **Finds unusual rows** with robust z-scores, IQR fences, z-scores and Isolation Forest, and keeps "unusual" apart from "wrong".
- **Scores quality** on six dimensions with visible formulas. Without evidence there is no score, not a perfect one.
- **Decides** with a policy that you control, and records the exact file, contract, policy and settings. Finished analyses cannot be changed.
- **Fits into your workflow:** web application, REST API, Python SDK, command line and a GitHub Action.

## Screenshots

| | |
|---|---|
| ![Quality report](docs/screenshots/quality-report.jpg) **Quality report** | ![Drift analysis](docs/screenshots/drift.jpg) **Drift analysis** |
| ![Profiling](docs/screenshots/profiling.jpg) **Profiling** | ![Contract editor](docs/screenshots/contracts.jpg) **Contract editor** |
| ![Lineage](docs/screenshots/lineage.jpg) **Lineage** | ![Quality policies](docs/screenshots/policies.jpg) **Quality policies** |

Everything in the pictures is a real result on the sample files. The scenery is drawn by [a script](scripts/scene/render.py).

## Quick start

You need Docker with Compose.

```bash
git clone https://github.com/LakshanGA-DEV/datasentiel.git
cd datasentiel
cp .env.example .env
# put a password into .env, for example the output of: openssl rand -hex 24
docker compose up --build --wait
```

Open http://localhost:3000, create a workspace and press **Load sample datasets**. The sample customer table has four versions: a trusted
one, a healthy one, a drifted one and a broken one.

Without Docker: see the [developer guide](docs/DEVELOPER_GUIDE.md).

## Example: stop a training run

Create an API key under *Integrations*, then:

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

I ran 4,200 synthetic datasets through the complete pipeline, most of them with a known fault, and counted what was found. All settings are the
defaults.

| | 1,000 rows | 10,000 rows |
|---|---|---|
| Clean datasets with a false drift alarm, DataSentinel | 0.7% | 0.0% |
| The same, one test per column at p < 0.05 | 34.3% | 37.7% |
| Numeric shifts found | 100% | 100% |
| Missing-value spikes, duplicates, schema changes found | 100% | 100% |
| Categorical shifts found (many are weak) | 84% | 73% |

Compared with plain PSI and with Evidently as well. DataSentinel is not better everywhere: on weak categorical changes with 10,000 rows,
Evidently's defaults find more. All numbers, intervals and weaknesses are in the [benchmark results](docs/BENCHMARK_RESULTS.md),
and [how they were made](docs/BENCHMARK_METHODOLOGY.md) is described too. Synthetic data says nothing about accuracy on yours.

Speed of a complete analysis with 13 columns on two cores: 10,000 rows: 0.4 s, 288 MB · 200,000 rows: 4.4 s, 432 MB · 2,000,000 rows: 47.0 s, 1,101 MB ([performance report](docs/PERFORMANCE_REPORT.md)).

```bash
python -m benchmarks.detection --quick     # one minute; without --quick about 25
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
statistics are compared with SciPy and with published examples. See the [testing strategy](docs/TESTING_STRATEGY.md).

## Limits you should know

- Weak changes in categorical columns are often missed with the default thresholds.
- Columns are compared one by one, and rows are assumed to be independent.
- Files only. There are no connectors to databases or object stores.
- Uploaded data can be archived but not deleted in the application.
- No e-mail, so no password reset and no alerts.

The full list is in [Known limitations](docs/KNOWN_LIMITATIONS.md).

## Roadmap

Not built yet, in the order I plan to look at them:

1. Deleting data with a record that it was deleted
2. Alerts by e-mail and webhook, scheduled checks
3. Connectors for PostgreSQL and S3-compatible storage
4. Drift across several columns at once
5. Projects with their own access rights

## Documentation

| Use | Understand | Operate | Judge |
|---|---|---|---|
| [Data contracts](docs/DATA_CONTRACTS.md) | [Product specification](docs/PRODUCT_SPECIFICATION.md) | [Deployment guide](docs/DEPLOYMENT_GUIDE.md) | [Benchmark results](docs/BENCHMARK_RESULTS.md) |
| [API reference](docs/API_REFERENCE.md) | [System architecture](docs/SYSTEM_ARCHITECTURE.md) | [Developer guide](docs/DEVELOPER_GUIDE.md) | [Benchmark methodology](docs/BENCHMARK_METHODOLOGY.md) |
| [Quality scoring and gate](docs/QUALITY_SCORING.md) | [Database schema](docs/DATABASE_SCHEMA.md) | [Security review](docs/SECURITY_REVIEW.md) | [Performance report](docs/PERFORMANCE_REPORT.md) |
| [Drift detection](docs/DRIFT_DETECTION.md) | [Statistical methodology](docs/STATISTICAL_METHODOLOGY.md) | [Testing strategy](docs/TESTING_STRATEGY.md) | [Release readiness](docs/RELEASE_READINESS.md) |
| [Anomaly detection](docs/ANOMALY_DETECTION.md) | [Architectural decisions](docs/ARCHITECTURAL_DECISIONS.md) | [Known limitations](docs/KNOWN_LIMITATIONS.md) | [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md) |

## Licence

[MIT](LICENSE)
