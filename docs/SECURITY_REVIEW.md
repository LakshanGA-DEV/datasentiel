# Security review

A review by the author of the code, with tests and probes against a running server. It is **not an independent penetration test**.

## What is protected

Uploaded datasets, accounts and keys, and the integrity of past decisions. Uploaded files, contracts, names and notes are treated as hostile
input. Workspaces must not see each other.

## Findings of the review of 1.1

| Severity | Finding | State |
|---|---|---|
| Medium | Uploaded personal data could not be removed without a database administrator | **Fixed.** Owners can erase a dataset with its files, versions and analyses, after typing its name. API keys can do it only with the owner role. The log keeps the event without any content |
| Low | The API documentation page loaded its viewer from a public CDN into the browser, and had no Content-Security-Policy | **Fixed.** The viewer is served by the API itself under `script-src 'self'`. `test_api_reference_loads_nothing_from_other_hosts` |
| Low | A worker that lost its job to another one kept computing and could try to store a second result | **Fixed.** It stops, and only a running analysis accepts a result |

New surface that was looked at: the **repair script** contains column names and values from the upload. They enter it only as Python literals, never as code or
comments, and the server never runs the script. `tests/engine/test_cleaning.py` builds scripts from hostile names and runs them.

## Findings of the review of 1.0

| Severity | Finding | State |
|---|---|---|
| High | The framework stored the whole body of an upload on disk before it checked who was calling, so a stranger could fill the disk | **Fixed.** Credentials are checked before the body is read. `test_strangers_cannot_make_the_server_store_a_body` fails without the fix |
| Medium | Any number of uploads could be parsed at once, each taking several times its size in memory | **Fixed.** `DS_CONCURRENT_UPLOADS`, 2 by default; others wait and then get 503 |
| Low | No Content-Security-Policy on pages and API answers | **Fixed.** Pages load from their own origin only. Inline scripts have to stay allowed, because Next.js writes its start data that way |
| Low | Behind the web server all visitors share one per-address login limit | **Open**, documented in the [deployment guide](DEPLOYMENT_GUIDE.md#client-addresses). The limit per account works |
| Low | Registration tells whether an e-mail address is taken | **Open.** Limited in rate. Avoiding it needs e-mail confirmation, which does not exist. Close registration on shared servers |
| Low | A server error writes a traceback to the log, and the text of an exception could contain a value from a file | **Open.** Known errors never do; this concerns unexpected ones |

No critical finding. No high or medium finding is open.

## Checklist

| Topic | What is done | Evidence |
|---|---|---|
| Upload validation | Extension and signature must agree; limits for bytes, rows, columns, and uncompressed size; checked while streaming | `test_bad_uploads_leave_nothing_behind`, `test_upload_size_limit`, `tests/engine/test_ingestion.py` |
| Path traversal | Paths are built from generated ids. File names are stored as text only | `test_file_names_never_become_paths`, `test_storage_keys_cannot_escape` |
| SQL injection | Every query is parameterised by SQLAlchemy; wildcards in searches are escaped | `test_sql_injection_attempts_are_plain_text`; no string-built SQL in `app/` |
| Code execution | No `eval`, no pickle. Contract expressions have their own parser. Patterns run on RE2, which cannot be slowed down by a clever pattern | `tests/engine/test_contracts.py`, `test_bad_uploads_leave_nothing_behind` (a pickle named .csv is refused) |
| Authentication | Every route except health, sign-in and registration needs it | `test_every_route_needs_authentication` walks through the published API |
| Authorisation | Roles viewer, editor, owner. A key never outranks its owner, also after a demotion | `test_roles`, `test_demotion_applies_to_existing_keys` |
| Tenant isolation | Foreign ids give 404 | `test_workspaces_cannot_see_each_other` |
| Passwords | Argon2id. Unknown accounts take as long as wrong passwords. A change ends all other sessions | `test_secrets_are_not_stored_in_clear`, `test_password_change_signs_out_other_sessions` |
| API keys, sessions | 256 random bits, only SHA-256 stored, expiry, revocation | `test_api_key_life_cycle`, `test_expired_key`, `test_sessions_expire` |
| Cross-site requests | Cookie is `HttpOnly` and `SameSite=Lax`, and changing requests need a header that forms cannot send | `test_cookie_requests_need_the_client_header` |
| Cross-site scripting | React escapes; no raw HTML in the web application. Reports escape every value and run under `default-src 'none'; sandbox` | Probe with `<script>` and `<img onerror>` in file, dataset and contract names: no raw tag in the HTML or Markdown report |
| CORS | Off by default | `test_security_headers` |
| Rate limits | Per caller, per account at sign-in, per address, per uploader; they keep working in each process when Redis is down | `test_rate_limits` |
| Secrets | None in the repository or its history. Compose refuses to start without a database password | Search of the complete history |
| Logging | Ids, paths, status and times. No request bodies and no dataset values | `app/logs.py`, `app/main.py` |
| Data leaving the server | None. No telemetry, no external calls by API, worker, web application or documentation page | Code search; J checks that the documentation page contacts no other host |
| Tampering with history | Database triggers; deletion only inside an erasure | `test_history_is_immutable_in_the_database`, `tests/api/test_life_cycle.py` |
| Containers | No root, no capabilities, no new privileges; database and Redis are not published; ports on `127.0.0.1` | `docker-compose.yml`, both Dockerfiles |
| Dependencies | Locked with hashes (Python) and with integrity values (npm) | `pip-audit`: no known vulnerabilities. `npm audit`: 0. Both on 29 December 2026 and in every CI run |

## Your part when you run it

HTTPS with `DS_COOKIE_SECURE=true`, closed registration, encrypted disks and backups if the data needs it, updates. See the
[deployment guide](DEPLOYMENT_GUIDE.md#before-others-use-it).

Found a problem? Open an issue that asks for a private contact, without the details.
