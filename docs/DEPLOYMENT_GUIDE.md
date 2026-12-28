# Deployment guide

## One machine with Docker Compose

```bash
git clone https://github.com/LakshanGA-DEV/datasentiel.git && cd datasentiel
cp .env.example .env
# set POSTGRES_PASSWORD in .env, for example to the output of: openssl rand -hex 24
docker compose up --build --wait
```

Open http://localhost:3000 and create the first account. All ports are bound to `127.0.0.1`, so nothing is reachable from outside until
you put a proxy in front.

| Service | Task |
|---|---|
| `web` | Web application, forwards `/api` to the API |
| `api` | REST API |
| `worker` | Runs the analyses |
| `migrate` | Updates the database once at start and ends |
| `postgres`, `redis` | Storage and signals. Not published to the host |

## Before others use it

1. **HTTPS.** Put a reverse proxy (Caddy, nginx, a load balancer) in front of port 3000 and set `DS_COOKIE_SECURE=true`.
2. **Close registration** after creating your account: `DS_ALLOW_REGISTRATION=false`. Add colleagues under *Settings → Workspace*.
3. **Backups** of the database and the `data` volume, taken together.
4. **Size limits** of the proxy: allow bodies of `DS_MAX_UPLOAD_MB` and timeouts of a few minutes.
5. **Costs.** The stack has no external services and no usage-based charges. On a cloud machine you pay for that machine and its disk. Disk use
   grows with every upload, because versions are kept.

## Settings

All start with `DS_`. Durations are in the unit of the name.

| Variable | Default | |
|---|---|---|
| `DS_DATABASE_URL`, `DS_REDIS_URL` | local servers | Addresses |
| `DS_DATA_DIR` | `data` | Uploaded files. API and workers need the same folder |
| `DS_ALLOW_REGISTRATION` | `true` | Whether anybody can create a workspace |
| `DS_SESSION_HOURS` | 168 | Length of a session |
| `DS_COOKIE_SECURE` | `false` | `true` behind HTTPS |
| `DS_CORS_ORIGINS` | `[]` | JSON list; needed only for other browser applications |
| `DS_MAX_UPLOAD_MB`, `DS_MAX_ROWS`, `DS_MAX_COLUMNS` | 200, 10,000,000, 1,000 | Refused above |
| `DS_MAX_UNCOMPRESSED_MB` | 4,096 | Protects against compressed files that explode |
| `DS_PARSE_BLOCK_MB` | 8 | CSV files are parsed in blocks of this size; a single row must fit into one |
| `DS_CONCURRENT_UPLOADS` | 2 | Files parsed at once by one API process |
| `DS_RATE_LIMIT_PER_MINUTE` | 600 | Per user or key |
| `DS_LOGIN_ATTEMPTS_PER_MINUTE` | 10 | Per account; five times this per address |
| `DS_UPLOADS_PER_MINUTE` | 30 | Per user |
| `DS_JOB_TIMEOUT_SECONDS` | 1,800 | An analysis is stopped after this |
| `DS_JOB_MAX_ATTEMPTS` | 3 | Starts of a job whose worker died |
| `DS_LOG_LEVEL` | `INFO` | |

Compose passes the common ones from `.env`; add others to `docker-compose.yml`.

## Client addresses

The API sees the web server as the sender of every browser request, so all visitors share the per-address limit for logins
(50 per minute by default). The limit per account is not affected. If you call the API directly behind your own proxy, start uvicorn with
`FORWARDED_ALLOW_IPS=<address of the proxy>`, and only when nobody can reach the API without that proxy.

## More capacity

`docker compose up --scale worker=3`. Workers take different jobs. API and workers must share the data volume, which on several machines
means a network file system. Plan memory with [PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md).

## Erasing data

An owner erases a dataset on its page or under *Datasets → Archived*, with `client.datasets.erase(name, confirm=name)` or with
`POST /api/v1/datasets/{id}/erasure`. Files, versions and analyses are deleted, including analyses of other datasets that were compared with it. Your
backups are not touched. `docker compose exec api python -m app.cleanup` lists files that nothing points to.

## Watching it

- `GET /healthz`: the process runs. `GET /readyz`: database and storage work; Redis is reported but not required.
- Logs are JSON lines with a request id. They contain ids, paths, status and times, never dataset contents.

## Updating

```bash
git pull && docker compose up --build --wait
```

Migrations run before the new version starts. Take a backup first.

From 1.0 to 1.1: stored analyses keep their results. Profiles are calculated again with the next analysis, because they contain more. The new checks
start with the action *warn*, so data that passed before can now get a WARNING; set them under *Quality Policies*.

## The gate in GitHub Actions

Copy [`examples/ci/dataset-gate.yml`](../examples/ci/dataset-gate.yml) into the repository that holds the data and create two secrets: the
address of your server and an API key with the editor role. The server must be reachable from the runner.
