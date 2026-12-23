# Developer guide

## Set up without containers

Python 3.12 or newer, Node 22 or newer, PostgreSQL 16, Redis.

```bash
createuser datasentinel --pwprompt          # password for local work: datasentinel
createdb datasentinel -O datasentinel
createdb datasentinel_test -O datasentinel  # used by the tests

python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.lock
pip install -e "backend[dev]" -e sdk

cd backend
alembic upgrade head
uvicorn app.main:app --reload --port 8000   # terminal 1
python -m app.worker                        # terminal 2

cd frontend && npm ci && npm run dev        # terminal 3, http://localhost:3000
```

Other addresses: set `DS_DATABASE_URL` and `DS_REDIS_URL` for the server, `DS_TEST_DATABASE_URL` and `DS_TEST_REDIS_URL` for the tests.

## Where things are

```
backend/datasentinel_engine   analysis, no web and no database
backend/app                   API, worker, persistence
backend/migrations            database migrations
sdk                           Python client and command line
frontend                      web application
benchmarks                    fault injection, baselines, performance, reports
scripts                       sample data, API reference, artwork
examples                      contract, workflow and training script
.github/actions/quality-gate  the GitHub Action
```

## Rules of the code base

- `ruff`, `mypy --strict`, `eslint` and `tsc` must pass.
- The engine never imports from `app`.
- Every user-visible number has a source in a result. No placeholder data, also not in the interface.
- Queries go through the helpers that filter by workspace. `test_workspaces_cannot_see_each_other` walks through the routes.
- After changing a response model: `python scripts/make_api_reference.py` and, with the API running, `npm run types` in `frontend`.
- Change a default threshold only together with a new benchmark run on new seeds.

## Common tasks

**A new rule type:** model in `contracts/models.py`, evaluation in `contracts/evaluator.py`, form fields in `frontend/src/lib/rules.ts`, tests,
[DATA_CONTRACTS.md](DATA_CONTRACTS.md).

**A new policy setting:** field in `GatePolicy`, a finding in `gate.py`, a control on the policies page, [QUALITY_SCORING.md](QUALITY_SCORING.md).

**Sample data:** `python scripts/make_sample_data.py` reproduces the files byte for byte.
