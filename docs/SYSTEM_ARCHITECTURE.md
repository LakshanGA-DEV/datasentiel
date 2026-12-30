# System architecture

DataSentinel is a modular monolith: one Python code base that runs as two processes (API and worker), one web application, PostgreSQL and Redis.

```mermaid
flowchart LR
  subgraph Clients
    UI[Next.js web app]
    SDK[Python SDK]
    CLI[CLI]
    GHA[GitHub Action]
  end
  UI -- same-origin /api proxy --> API
  SDK --> API
  CLI --> SDK
  GHA --> CLI
  API[FastAPI service] --> PG[(PostgreSQL)]
  API -- wake-up signal --> R[(Redis)]
  API --> FS[(File store)]
  R --> W[Worker]
  W --> PG
  W --> FS
  W --> E[Analysis engine]
  API --> E
```

## Layers

| Layer | Package | Knows about |
|---|---|---|
| Analysis engine | `backend/datasentinel_engine` | Files, columns, statistics. No web, no database |
| Service | `backend/app` | HTTP, users, persistence, jobs |
| Client | `sdk/datasentinel` | The public REST API only |
| Web | `frontend` | The public REST API only |

The engine can be imported and tested on its own. The benchmark suite does exactly that.

## Engine modules

| Module | Responsibility |
|---|---|
| `ingestion/` | Format checks, encoding, malformed rows, type inference, columnar storage |
| `profiling.py` | Column and dataset statistics, hints about identifiers, personal data and typing errors |
| `placeholders.py` | Values that stand for "missing" |
| `relationships.py` | How pairs of columns go together, and whether that changed |
| `leakage.py` | Columns that give the label away |
| `labels.py` | Labels that the rest of the data speaks against, on request |
| `cleaning.py` | A pandas script that repairs what the profile found |
| `schema.py` | Schema fingerprint and schema comparison |
| `contracts/` | Rule models, evaluation, safe expression language |
| `drift/` | Metrics, multiple-testing correction, classification policy |
| `anomaly.py` | Robust z, IQR, z-score, Isolation Forest, placeholders |
| `scoring.py` | Six quality dimensions and their weighted score |
| `gate.py` | Policy evaluation, decision record |
| `explain.py` | Template explanations built from results |
| `report.py` | JSON, Markdown and HTML reports |

## Analysis flow

1. The upload is streamed to disk while its size, SHA-256 and encoding are checked.
2. CSV rows are parsed as text; types are inferred over **all** values, then a typed columnar copy is written. Unparseable tokens stay visible.
3. The API stores the version, creates an analysis and a job in one transaction, then signals Redis.
4. The worker claims the job in PostgreSQL, runs the stages in a child process and sends heartbeats.
5. The result is written once, and only while the analysis is still running. A database trigger rejects later changes to a completed analysis.

PostgreSQL is the source of truth for jobs. Redis only wakes the worker, so losing Redis delays work and never loses it.

## Memory model

Analyses read the columnar copy one column at a time, so memory grows with the number of rows and not with rows × columns. Exact quantiles need one full column in memory. Uploads above the configured byte, row, column or uncompressed-size limits are refused with an explicit error; data is never sampled without saying so. Relations use at most 50,000 rows and the leakage check 20,000, evenly spaced over the file.
