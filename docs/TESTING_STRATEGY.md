# Testing strategy

| Level | Where | What it proves |
|---|---|---|
| Engine | `backend/tests/engine` | Statistics agree with SciPy and with worked examples; every rule type; ingestion of damaged files; scoring and gate |
| API | `backend/tests/api` | The HTTP interface with a **real PostgreSQL and Redis**: journeys, access rights, immutability, crashes, timeouts, races |
| SDK and CLI | `sdk/tests` | Client against the real application and worker, exit codes included |
| Components | `frontend/tests` | Formatting, tables, charts, forms, states |
| Browser | `frontend/e2e` | The complete journey in Chrome against the running stack, on desktop and phone size |
| Containers | `stack` job in CI | The documented start-up on a clean machine, the GitHub Action, the browser journey, a restart |

There are no mocks between our own parts. Where a test replaces something, it is to cause a failure on purpose: a worker that dies, Redis
that is gone, a job that never ends.

## Running

```bash
# PostgreSQL and Redis must be running; see DEVELOPER_GUIDE.md
cd backend && pytest --cov=app --cov=datasentinel_engine
pytest sdk/tests                    # from the repository root
cd frontend && npm test
cd frontend && npm run e2e          # against a running stack at localhost:3000
```

## Independent references

A test that repeats the formula of the code proves nothing. Correctness of the statistics therefore rests on:

- SciPy's separate implementations, on random samples of different sizes and with ties;
- published examples and values worked out by hand;
- simulation: do the error rates hold that the theory promises?
- injected faults with known truth (the benchmark), in synthetic and in real data.

## Not covered

- Load with many simultaneous users.
- Browsers other than Chrome.
- A formal accessibility audit. The browser tests run axe with the WCAG 2.2 AA rules on every page and check names of controls, overflow and keyboard
  dialogs. A program finds only some of the barriers; nobody tested with a screen reader.
- An upgrade of a large installation. The migration from 1.0 is tested in both directions on stored versions, and was carried out on a database with 130 of them.
