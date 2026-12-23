"""Write docs/API_REFERENCE.md from the application's own OpenAPI description.

    python scripts/make_api_reference.py          # write
    python scripts/make_api_reference.py --check  # fail when the file is out of date
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.main import app  # noqa: E402

TARGET = ROOT / "docs" / "API_REFERENCE.md"
INTRO = """# API reference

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
"""


def _name(schema: dict[str, Any]) -> str:
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1].replace("_", " ").strip()
    if "anyOf" in schema:
        return " or ".join(dict.fromkeys(_name(s) for s in schema["anyOf"]))
    if schema.get("type") == "array":
        return f"list of {_name(schema.get('items', {}))}"
    if "enum" in schema:
        return ", ".join(f"`{v}`" for v in schema["enum"])
    if "const" in schema:
        return f"`{schema['const']}`"
    return str(schema.get("format") or schema.get("type") or "any")


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _fields(schema: dict[str, Any], schemas: dict[str, Any]) -> list[str]:
    if "$ref" in schema:
        schema = schemas[schema["$ref"].rsplit("/", 1)[-1]]
    required = set(schema.get("required", []))
    rows = []
    for name, field in schema.get("properties", {}).items():
        rows.append(f"| `{name}` | {_cell(_name(field))} | {'yes' if name in required else ''} | {_cell(field.get('description', ''))} |")
    return rows


def render() -> str:
    spec = app.openapi()
    schemas = spec["components"]["schemas"]
    groups: dict[str, list[str]] = {}
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            tag = (operation.get("tags") or ["Other"])[0]
            out = [f"### `{method.upper()} {path.removeprefix('/api/v1')}`", ""]
            text = operation.get("description") or operation.get("summary", "")
            out += [text.strip(), ""]
            rows = [
                f"| `{p['name']}` | {_cell(_name(p['schema']))} | {'yes' if p.get('required') else ''} | in {p['in']}. {_cell(p.get('description', ''))} |"
                for p in operation.get("parameters", [])
            ]
            for content in operation.get("requestBody", {}).get("content", {}).values():
                rows += _fields(content["schema"], schemas)
            if rows:
                out += ["| Field | Type | Required | Notes |", "|---|---|---|---|", *rows, ""]
            for status, response in operation["responses"].items():
                if status.startswith("2"):
                    body = next(iter(response.get("content", {}).values()), {}).get("schema")
                    out += [f"Returns `{status}`" + (f": {_name(body)}." if body else "."), ""]
            groups.setdefault(tag, []).append("\n".join(out))
    parts = [INTRO]
    for tag, entries in groups.items():
        parts += [f"## {tag}\n", *entries]
    return "\n".join(parts).rstrip() + "\n"


if __name__ == "__main__":
    text = render()
    if "--check" in sys.argv:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            raise SystemExit("docs/API_REFERENCE.md is out of date. Run: python scripts/make_api_reference.py")
        print("docs/API_REFERENCE.md is up to date")
    else:
        TARGET.write_text(text, encoding="utf-8")
        print(f"Wrote {TARGET.relative_to(ROOT)}")
