# API reference

<!-- Written by `python scripts/make_api_reference.py`. Do not edit by hand. -->

Base address: `/api/v1`. A running server shows an interactive version at `/api/v1/docs` and the OpenAPI document at
`/api/v1/openapi.json`.

## Conventions

**Authentication.** Send `Authorization: Bearer <API key>`. Create keys under *Integrations* in the web application. A key has a role
(`viewer`, `editor`, `owner`) that never exceeds the role of its owner. Browsers use a session cookie, and then every changing request
also needs the header `X-DataSentinel-Client`, which protects against cross-site requests.

**Errors** always look like this. `request_id` is also in the header `X-Request-Id` and in the server log.

```json
{"error": {"code": "not_found", "message": "Dataset not found.", "details": null, "request_id": "…"}}
```

| Status | Meaning |
|---|---|
| 401 | No valid key or session |
| 403 | The role is not sufficient |
| 404 | It does not exist, or it belongs to another workspace |
| 409 | Conflict with the current state, such as a name in use |
| 413 | Larger than the limit |
| 422 | The request or the file is not valid; the message says why |
| 429 | Too many requests; wait for `Retry-After` seconds |
| 503 | Busy; try again |

**Lists** take `limit` (up to 200) and `offset`, and return `items`, `total`, `limit` and `offset`.

**Analyses run in the background.** A request returns `202` and an id. Poll `GET /analyses/{analysis_id}` until `status` is
`completed`, `failed` or `cancelled`. The SDK does this for you.

## Health

### `GET /healthz`

The process is up.

Returns `200`: object.

### `GET /readyz`

The service can do useful work. Redis is optional; PostgreSQL is not.

Returns `200`: object.

### `GET /limits`

Upload limits, so that clients can check before sending.

Returns `200`: object.

## Accounts

### `POST /auth/register`

Create a workspace and its first owner, and sign in.

| Field | Type | Required | Notes |
|---|---|---|---|
| `email` | string | yes |  |
| `name` | string | yes |  |
| `password` | string | yes |  |
| `workspace` | string |  |  |

Returns `201`: MeOut.

### `POST /auth/login`

Login

| Field | Type | Required | Notes |
|---|---|---|---|
| `email` | string | yes |  |
| `password` | string | yes |  |

Returns `200`: MeOut.

### `POST /auth/logout`

Logout

Returns `204`.

### `GET /me`

Me

Returns `200`: MeOut.

### `PATCH /me`

Update Me

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes |  |

Returns `200`: MeOut.

### `POST /me/password`

Change the password and sign out every other session.

| Field | Type | Required | Notes |
|---|---|---|---|
| `current_password` | string | yes |  |
| `new_password` | string | yes |  |

Returns `204`.

### `PATCH /workspace`

Update Workspace

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes |  |

Returns `200`: WorkspaceOut.

### `GET /workspace/members`

Members

Returns `200`: list of UserOut.

### `POST /workspace/members`

Add a colleague with a first password that they should change.

| Field | Type | Required | Notes |
|---|---|---|---|
| `email` | string | yes |  |
| `name` | string | yes |  |
| `role` | Role | yes |  |
| `password` | string | yes |  |

Returns `201`: UserOut.

### `PATCH /workspace/members/{user_id}`

Update Member

| Field | Type | Required | Notes |
|---|---|---|---|
| `user_id` | uuid | yes | in path.  |
| `role` | Role or null |  |  |
| `active` | boolean or null |  |  |

Returns `200`: UserOut.

### `GET /api-keys`

Your own keys. Owners see every key of the workspace.

Returns `200`: list of ApiKeyOut.

### `POST /api-keys`

Create Api Key

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes |  |
| `role` | Role |  |  |
| `expires_in_days` | integer or null |  |  |

Returns `201`: ApiKeyCreated.

### `DELETE /api-keys/{key_id}`

Revoke Api Key

| Field | Type | Required | Notes |
|---|---|---|---|
| `key_id` | uuid | yes | in path.  |

Returns `204`.

## Datasets

### `GET /datasets`

List Datasets

| Field | Type | Required | Notes |
|---|---|---|---|
| `search` | string |  | in query.  |
| `project` | string or null |  | in query.  |
| `status` | `healthy`, `attention`, `blocked`, `not_evaluated` or null |  | in query.  |
| `archived` | boolean |  | in query.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page DatasetOut.

### `POST /datasets`

Create a dataset from its first file. Profiling starts by itself.

| Field | Type | Required | Notes |
|---|---|---|---|
| `file` | binary | yes | A .csv or .parquet file |
| `name` | string |  |  |
| `description` | string |  |  |
| `project` | string |  |  |
| `target_column` | string or null |  |  |
| `source` | string |  |  |
| `note` | string |  |  |
| `encoding` | string |  |  |
| `delimiter` | string or null |  |  |
| `text_columns` | list of string |  | CSV columns to keep exactly as written, such as labels. Only an empty cell is missing. |

Returns `201`: UploadOut.

### `GET /projects`

Project names in use.

Returns `200`: list of string.

### `GET /datasets/{dataset}`

``dataset`` is an id or a name.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset` | string | yes | in path.  |

Returns `200`: DatasetOut.

### `PATCH /datasets/{dataset_id}`

Change details and release settings. Send ``null`` to clear a setting.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |
| `name` | string or null |  |  |
| `description` | string or null |  |  |
| `project` | string or null |  |  |
| `target_column` | string or null |  |  |
| `contract_id` | uuid or null |  |  |
| `policy_id` | uuid or null |  |  |
| `baseline_version_id` | uuid or null |  |  |

Returns `200`: DatasetOut.

### `DELETE /datasets/{dataset_id}`

Archive a dataset. Its versions and analyses remain readable.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |

Returns `204`.

### `POST /datasets/{dataset_id}/restore`

Bring an archived dataset back.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |

Returns `200`: DatasetOut.

### `GET /datasets/{dataset_id}/erasure`

What erasing the dataset would remove. Changes nothing.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |

Returns `200`: ErasurePreview.

### `POST /datasets/{dataset_id}/erasure`

Delete the dataset, its files, versions and analyses for good. Owners only.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |
| `confirm` | string | yes | The dataset's name, typed again. |

Returns `200`: ErasurePreview.

### `GET /datasets/{dataset_id}/history`

Size, quality and drift of each version, oldest first. Name a ``column`` to follow it as well.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |
| `column` | string or null |  | in query.  |

Returns `200`: HistoryOut.

### `GET /datasets/{dataset_id}/versions`

List Versions

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page VersionSummary.

### `POST /datasets/{dataset_id}/versions`

Add a version. The same file content is never stored twice.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |
| `file` | binary | yes |  |
| `parent_version_id` | uuid or null |  |  |
| `source` | string |  |  |
| `note` | string |  |  |
| `encoding` | string |  |  |
| `delimiter` | string or null |  |  |
| `text_columns` | list of string |  | CSV columns to keep exactly as written, such as labels. Only an empty cell is missing. |

Returns `201`: UploadOut.

### `GET /dataset-versions/{version_id}`

Get Version

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |

Returns `200`: VersionOut.

### `GET /dataset-versions/{version_id}/preview`

Preview

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: PreviewOut.

### `GET /dataset-versions/{version_id}/profile`

Profile

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |

Returns `200`: ProfileOut.

### `GET /dataset-versions/{version_id}/cleaning`

Repairs for the problems in the profile, as a pandas script to run on your own copy.

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |

Returns `200`: CleaningPlan.

### `POST /dataset-versions/{version_id}/contract-draft`

Create a contract that describes this version. Review it before use.

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |
| `name` | string |  | in query.  |

Returns `201`: ContractOut.

### `GET /datasets/{dataset_id}/lineage`

Get Lineage

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid | yes | in path.  |

Returns `200`: LineageOut.

### `POST /dataset-versions/{version_id}/links`

Record a source, transformation, experiment or model connected to a version.

| Field | Type | Required | Notes |
|---|---|---|---|
| `version_id` | uuid | yes | in path.  |
| `kind` | `source`, `transformation`, `experiment`, `model` | yes |  |
| `name` | string | yes |  |
| `uri` | string |  |  |
| `note` | string |  |  |

Returns `201`: LinkOut.

### `DELETE /lineage-links/{link_id}`

Remove Link

| Field | Type | Required | Notes |
|---|---|---|---|
| `link_id` | uuid | yes | in path.  |

Returns `204`.

### `POST /samples`

Load the bundled synthetic files as real datasets. Nothing is precomputed.

Returns `201`: list of DatasetOut.

## Contracts

### `GET /contracts`

List Contracts

| Field | Type | Required | Notes |
|---|---|---|---|
| `search` | string |  | in query.  |
| `archived` | boolean |  | in query.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page ContractOut.

### `POST /contracts`

Create Contract

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes |  |
| `description` | string |  |  |
| `body` | Contract | yes |  |
| `note` | string |  |  |

Returns `201`: ContractOut.

### `GET /contracts/{contract}`

``contract`` is an id or a name.

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract` | string | yes | in path.  |

Returns `200`: ContractOut.

### `PATCH /contracts/{contract_id}`

Rename Contract

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |
| `name` | string or null |  |  |
| `description` | string or null |  |  |

Returns `200`: ContractOut.

### `DELETE /contracts/{contract_id}`

Archive Contract

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |

Returns `204`.

### `GET /contracts/{contract_id}/versions`

Contract Versions

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |

Returns `200`: list of ContractVersionOut.

### `POST /contracts/{contract_id}/versions`

Save edited rules as a new version. Earlier versions never change.

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |
| `body` | Contract | yes |  |
| `note` | string |  |  |

Returns `201`: ContractOut.

### `POST /contracts/{contract_id}/rules`

Add one rule, or replace the rule with the same id, as a new version.

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |
| `rule` | any | yes |  |
| `note` | string |  |  |

Returns `201`: ContractOut.

### `POST /contracts/{contract_id}/restore`

Restore Contract

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |

Returns `200`: ContractOut.

### `GET /contracts/{contract_id}/analyses`

Validation history: every analysis that used this contract.

| Field | Type | Required | Notes |
|---|---|---|---|
| `contract_id` | uuid | yes | in path.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page AnalysisSummary.

## Policies

### `GET /policies`

List Policies

| Field | Type | Required | Notes |
|---|---|---|---|
| `search` | string |  | in query.  |
| `archived` | boolean |  | in query.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page PolicyOut.

### `POST /policies`

Create Policy

| Field | Type | Required | Notes |
|---|---|---|---|
| `name` | string | yes |  |
| `description` | string |  |  |
| `body` | GatePolicy |  |  |
| `note` | string |  |  |
| `is_default` | boolean |  |  |

Returns `201`: PolicyOut.

### `GET /policies/{policy}`

``policy`` is an id or a name.

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy` | string | yes | in path.  |

Returns `200`: PolicyOut.

### `PATCH /policies/{policy_id}`

Rename Policy

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |
| `name` | string or null |  |  |
| `description` | string or null |  |  |

Returns `200`: PolicyOut.

### `DELETE /policies/{policy_id}`

Archive Policy

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |

Returns `204`.

### `POST /policies/{policy_id}/restore`

Restore Policy

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |

Returns `200`: PolicyOut.

### `GET /policies/{policy_id}/versions`

Policy Versions

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |

Returns `200`: list of PolicyVersionOut.

### `POST /policies/{policy_id}/versions`

Save Policy

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |
| `body` | GatePolicy | yes |  |
| `note` | string |  |  |

Returns `201`: PolicyOut.

### `POST /policies/{policy_id}/default`

Make Default

| Field | Type | Required | Notes |
|---|---|---|---|
| `policy_id` | uuid | yes | in path.  |

Returns `200`: PolicyOut.

## Analyses

### `GET /analyses`

Newest first. Automatic profile runs are hidden unless asked for.

| Field | Type | Required | Notes |
|---|---|---|---|
| `dataset_id` | uuid or null |  | in query.  |
| `kind` | list of AnalysisKind or null |  | in query.  |
| `decision` | `PASS`, `WARNING`, `BLOCK` or null |  | in query.  |
| `status` | RunStatus or null |  | in query.  |
| `include_profiles` | boolean |  | in query.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page AnalysisSummary.

### `POST /analyses`

Queue an analysis and return at once. Poll ``GET /analyses/{id}``.

| Field | Type | Required | Notes |
|---|---|---|---|
| `kind` | AnalysisKind |  |  |
| `dataset` | string or null |  | Dataset id or name. Its latest version is used. |
| `dataset_version_id` | uuid or null |  |  |
| `reference_version_id` | uuid or null |  |  |
| `contract` | string or null |  | Contract id or name. |
| `policy` | string or null |  | Policy id or name. |
| `config` | AnalysisConfig or null |  |  |

Returns `202`: AnalysisSummary.

### `GET /analyses/{analysis_id}`

Get Analysis

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |

Returns `200`: AnalysisOut.

### `GET /analyses/{analysis_id}/status`

The analysis without its result: cheap to poll.

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |

Returns `200`: AnalysisSummary.

### `GET /analyses/{analysis_id}/decision`

Get Decision

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |

Returns `200`: DecisionOut.

### `GET /analyses/{analysis_id}/rules/{rule_id}/rows`

All row numbers that break a rule, so that one bad record can be found again.

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |
| `rule_id` | string | yes | in path.  |
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: RuleRowsOut.

### `GET /analyses/{analysis_id}/report`

Get Report

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |
| `format` | `html`, `markdown`, `json` |  | in query.  |
| `download` | boolean |  | in query.  |

Returns `200`.

### `POST /analyses/{analysis_id}/retry`

Retry Analysis

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |

Returns `202`: AnalysisSummary.

### `POST /analyses/{analysis_id}/cancel`

Cancel Analysis

| Field | Type | Required | Notes |
|---|---|---|---|
| `analysis_id` | uuid | yes | in path.  |

Returns `200`: AnalysisSummary.

## Overview

### `GET /overview`

Get Overview

| Field | Type | Required | Notes |
|---|---|---|---|
| `days` | integer |  | in query.  |

Returns `200`: OverviewOut.

### `GET /notifications`

Get Notifications

Returns `200`: NotificationsOut.

### `POST /notifications/read`

Read Notifications

Returns `204`.

### `GET /search`

Find datasets, contracts and policies by name, and analyses by id or dataset name.

| Field | Type | Required | Notes |
|---|---|---|---|
| `q` | string | yes | in query.  |

Returns `200`: list of SearchHit.

### `GET /audit-events`

Audit Events

| Field | Type | Required | Notes |
|---|---|---|---|
| `limit` | integer |  | in query.  |
| `offset` | integer |  | in query.  |

Returns `200`: Page AuditOut.
