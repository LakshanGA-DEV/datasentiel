# Database schema

PostgreSQL 16. Tables are defined in [`backend/app/models.py`](../backend/app/models.py), migrations are in
[`backend/migrations`](../backend/migrations). CI fails when the two disagree (`alembic check`).

```mermaid
erDiagram
  workspaces ||--o{ users : has
  users ||--o{ login_sessions : opens
  users ||--o{ api_keys : owns
  workspaces ||--o{ datasets : has
  workspaces ||--o{ contracts : has
  workspaces ||--o{ policies : has
  datasets ||--|{ dataset_versions : "has"
  dataset_versions |o--o{ dataset_versions : "parent of"
  contracts ||--|{ contract_versions : has
  policies ||--|{ policy_versions : has
  dataset_versions ||--o{ analyses : "is checked by"
  dataset_versions |o--o{ analyses : "is reference of"
  contract_versions |o--o{ analyses : "is applied in"
  policy_versions |o--o{ analyses : "decides"
  analyses ||--o| jobs : "runs as"
  dataset_versions ||--o{ lineage_links : has
  workspaces ||--o{ audit_events : records
```

| Table | Holds | Notes |
|---|---|---|
| `workspaces` | The tenant | Every query is limited to the caller's workspace |
| `users` | E-mail, name, role, argon2 hash | E-mail is unique regardless of case |
| `login_sessions` | SHA-256 of the session token, expiry | Token itself is never stored |
| `api_keys` | SHA-256 of the key, visible prefix, role, expiry | Key itself is shown once |
| `datasets` | Name, project label, target column, attached contract, policy and baseline | Name is unique among active datasets |
| `dataset_versions` | File hash, schema fingerprint, size, ingestion record, how the file was read (`reading_key`), profile, parent | One row per dataset, file content and reading options, so a file uploaded again with the right delimiter is a new version |
| `contracts`, `policies` | Name and description | One default policy per workspace |
| `contract_versions`, `policy_versions` | The rules or the policy as JSON, with a hash | Never change |
| `analyses` | What was analysed with which versions and settings, status, result as JSON, decision and its hash | Never change after completion |
| `jobs` | Queue entry: status, attempts, heartbeat, worker | One per analysis |
| `lineage_links` | Sources, transformations, experiments and models around a version | |
| `audit_events` | Who did what and when | Never change |

## Guarantees given by the database

- **One exception:** erasing a dataset. The deletion has to switch the protection off for its own transaction with
  `SET LOCAL datasentinel.erase = 'on'`, which only [`app/services/erasure.py`](../backend/app/services/erasure.py) does. Changing a row stays impossible even then, and the
  audit log keeps who erased which dataset and when.
- `analyses`: a completed row rejects `UPDATE` and `DELETE`, and a row cannot become `completed` without a result.
- `contract_versions`, `policy_versions`, `audit_events`: every `UPDATE` and `DELETE` is rejected.
- `dataset_versions`: the content columns (hash, number, storage key, ingestion record) cannot change. The profile can be added.
- Version numbers are unique per dataset, contract and policy, also when two uploads arrive at once.

`tests/api/test_versions_and_jobs.py` tries to change each of these with plain SQL and expects the refusal.

## Files

Uploaded files are not in the database. `DS_DATA_DIR` holds one folder per version, `<workspace id>/<version id>/`, with the original
file and its columnar copy. **Back up the folder and the database together.** `python -m app.cleanup` lists folders that no version points to,
for example after a crash in the middle of an upload; `--delete` removes them.

## Migrations

| Revision | Release | Change |
|---|---|---|
| `0001` | 1.0 | All tables and triggers |
| `0002` | 1.1 | `reading_key`, and deletion inside an erasure |

```bash
cd backend
alembic upgrade head                              # apply
alembic revision --autogenerate -m "what changes" # after editing models.py; review the file
```
