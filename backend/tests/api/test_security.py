from __future__ import annotations

import pickle
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from app import storage
from app.config import get_settings
from app.db import get_engine
from app.models import utcnow
from app.services import datasets

from .conftest import PASSWORD, Api, client

SMALL = b"a,b\n1,x\n2,y\n"


def with_key(key: str) -> Api:
    api = client()
    api.headers = {"Authorization": f"Bearer {key}"}
    return api


def new_key(api: Api, role: str = "editor", **body) -> dict:
    return api.ok("POST", "/api-keys", json={"name": "ci", "role": role, **body})


def test_every_route_needs_authentication():
    """Walk the published API, so that a new route cannot be forgotten."""
    api = client()
    public = {"/api/v1/auth/register", "/api/v1/auth/login", "/api/v1/auth/logout", "/healthz", "/readyz"}
    paths = api.get("/api/v1/openapi.json").json()["paths"]
    checked = 0
    for path, methods in paths.items():
        if path in public:
            continue
        url = path
        while "{" in url:
            url = url[: url.index("{")] + str(uuid.uuid4()) + url[url.index("}") + 1 :]
        for method in methods:
            response = api.request(method.upper(), url)
            assert response.status_code == 401, f"{method} {path} gave {response.status_code}"
            checked += 1
    assert checked > 45


def test_login_and_logout(signup):
    signup()
    api = client()
    wrong = api.refused(401, "POST", "/auth/login", json={"email": "owner@example.com", "password": "nope"})
    unknown = api.refused(401, "POST", "/auth/login", json={"email": "ghost@example.com", "password": "nope"})
    # The answer must not reveal which addresses exist.
    assert wrong["message"] == unknown["message"]
    response = api.post("/api/v1/auth/login", json={"email": "OWNER@example.com", "password": PASSWORD})
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    api.ok("GET", "/me")
    api.ok("POST", "/auth/logout")
    api.refused(401, "GET", "/me")


def test_sessions_expire(api):
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE sessions SET expires_at = :t"), {"t": utcnow() - timedelta(seconds=1)})
    api.refused(401, "GET", "/me")


def test_cookie_requests_need_the_client_header(api):
    del api.headers["X-DataSentinel-Client"]
    api.ok("GET", "/me")
    assert api.refused(403, "PATCH", "/me", json={"name": "x"})["code"] == "csrf"


def test_password_change_signs_out_other_sessions(api):
    other = client()
    other.ok("POST", "/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    api.refused(422, "POST", "/me/password", json={"current_password": "wrong", "new_password": "a-new-password-1"})
    api.ok("POST", "/me/password", json={"current_password": PASSWORD, "new_password": "a-new-password-1"})
    api.ok("GET", "/me")
    other.refused(401, "GET", "/me")


def test_secrets_are_not_stored_in_clear(api):
    key = new_key(api)["key"]
    with get_engine().connect() as connection:
        stored = str(connection.execute(text("SELECT * FROM api_keys")).all())
        users = str(connection.execute(text("SELECT * FROM users")).all())
        sessions = str(connection.execute(text("SELECT * FROM sessions")).all())
    assert key not in stored
    assert key.split("_", 2)[2] not in stored
    assert PASSWORD not in users
    assert "$argon2id$" in users
    assert api.cookies["ds_session"] not in sessions
    assert "key" not in api.ok("GET", "/api-keys")[0]


def test_api_key_life_cycle(api):
    created = new_key(api)
    machine = with_key(created["key"])
    assert machine.ok("GET", "/me")["effective_role"] == "editor"
    machine.upload(SMALL)
    # Keys do data work. They cannot mint keys or manage people.
    machine.refused(403, "POST", "/api-keys", json={"name": "again"})
    machine.refused(403, "PATCH", "/me", json={"name": "x"})
    api.ok("DELETE", f"/api-keys/{created['id']}")
    machine.refused(401, "GET", "/me")
    with_key("dsk_00000000_nope").refused(401, "GET", "/me")


def test_expired_key(api):
    created = new_key(api, expires_in_days=1)
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE api_keys SET expires_at = :t"), {"t": utcnow()})
    with_key(created["key"]).refused(401, "GET", "/me")


@pytest.fixture
def member(api):
    def add(role: str) -> tuple[Api, dict]:
        body = {"email": f"{role}@example.com", "name": role, "role": role, "password": PASSWORD}
        user = api.ok("POST", "/workspace/members", json=body)
        other = client()
        other.ok("POST", "/auth/login", json={"email": body["email"], "password": PASSWORD})
        return other, user

    return add


def test_roles(api, member):
    dataset = api.upload(SMALL)["dataset"]["id"]
    viewer, _ = member("viewer")
    editor, _ = member("editor")
    viewer.ok("GET", f"/datasets/{dataset}")
    viewer.refused(403, "POST", "/datasets", files={"file": ("a.csv", SMALL)})
    viewer.refused(403, "POST", "/analyses", json={"dataset": dataset})
    viewer.refused(403, "DELETE", f"/datasets/{dataset}")
    viewer.refused(403, "POST", "/api-keys", json={"name": "x", "role": "viewer"})
    editor.upload(SMALL + b"3,z\n", dataset=dataset)
    editor.refused(403, "GET", "/audit-events")
    editor.refused(403, "PATCH", "/workspace", json={"name": "Mine now"})
    editor.refused(403, "POST", "/api-keys", json={"name": "x", "role": "owner"})
    assert api.ok("GET", "/audit-events")["total"] > 3


def test_demotion_applies_to_existing_keys(api, member):
    editor, user = member("editor")
    machine = with_key(new_key(editor)["key"])
    machine.upload(SMALL)
    api.ok("PATCH", f"/workspace/members/{user['id']}", json={"role": "viewer"})
    machine.refused(403, "POST", "/datasets", files={"file": ("a.csv", SMALL)})
    api.ok("PATCH", f"/workspace/members/{user['id']}", json={"active": False})
    machine.refused(401, "GET", "/me")
    editor.refused(401, "GET", "/me")


def test_last_owner_cannot_leave(api):
    me = api.ok("GET", "/me")["user"]["id"]
    api.refused(409, "PATCH", f"/workspace/members/{me}", json={"role": "viewer"})
    api.refused(409, "PATCH", f"/workspace/members/{me}", json={"active": False})


def test_workspaces_cannot_see_each_other(signup, work):
    ours, theirs = signup("a@example.com"), signup("b@example.com")
    created = ours.upload(SMALL)
    dataset, version = created["dataset"]["id"], created["version"]["id"]
    work()
    contract = ours.ok("POST", f"/dataset-versions/{version}/contract-draft?name=c")["id"]
    policy = ours.ok("GET", "/policies")["items"][0]["id"]
    analysis = ours.ok("POST", "/analyses", json={"dataset": dataset, "contract": contract})["id"]
    work()
    key = new_key(ours)["id"]
    link = ours.ok("POST", f"/dataset-versions/{version}/links", json={"kind": "model", "name": "m"})["id"]
    member = ours.ok("GET", "/workspace/members")[0]["id"]
    for method, path, body in [
        ("GET", f"/datasets/{dataset}", None),
        ("PATCH", f"/datasets/{dataset}", {"name": "stolen"}),
        ("DELETE", f"/datasets/{dataset}", None),
        ("GET", f"/datasets/{dataset}/versions", None),
        ("GET", f"/datasets/{dataset}/lineage", None),
        ("GET", f"/dataset-versions/{version}", None),
        ("GET", f"/dataset-versions/{version}/preview", None),
        ("GET", f"/dataset-versions/{version}/profile", None),
        ("POST", f"/dataset-versions/{version}/links", {"kind": "model", "name": "x"}),
        ("DELETE", f"/lineage-links/{link}", None),
        ("GET", f"/contracts/{contract}", None),
        ("POST", f"/contracts/{contract}/versions", {"body": {"rules": [{"id": "a", "type": "row_count", "min": 1}]}}),
        ("GET", f"/policies/{policy}", None),
        ("POST", f"/policies/{policy}/default", None),
        ("GET", f"/analyses/{analysis}", None),
        ("GET", f"/analyses/{analysis}/report", None),
        ("GET", f"/analyses/{analysis}/decision", None),
        ("POST", f"/analyses/{analysis}/cancel", None),
        ("POST", "/analyses", {"dataset_version_id": version}),
        ("DELETE", f"/api-keys/{key}", None),
        ("PATCH", f"/workspace/members/{member}", {"role": "viewer"}),
    ]:
        theirs.refused(404, method, path, json=body)
    own = theirs.upload(SMALL + b"9,q\n")
    theirs.refused(404, "PATCH", f"/datasets/{own['dataset']['id']}", json={"contract_id": contract})
    theirs.refused(404, "PATCH", f"/datasets/{own['dataset']['id']}", json={"baseline_version_id": version})
    theirs.refused(404, "POST", "/analyses", json={"dataset": own["dataset"]["id"], "reference_version_id": version})
    hits = theirs.ok("GET", "/search", params={"q": "data"})
    assert [h["id"] for h in hits if h["type"] != "policy"] == [own["dataset"]["id"]]
    assert theirs.ok("GET", "/overview")["analyses"]["total"] == 0


@pytest.mark.parametrize(
    "name", ["../../etc/passwd.csv", "..\\..\\evil.csv", "/abs/path.csv", "a\x00b.csv", "x" * 400 + ".csv"]
)
def test_file_names_never_become_paths(api, name):
    response = api.post("/api/v1/datasets", files={"file": (name, SMALL)}, data={"name": "n"})
    assert response.status_code in (201, 422)
    root = get_settings().data_dir.resolve()
    for path in root.rglob("*"):
        assert path.name in {"original", "table.parquet"} or uuid.UUID(path.name)
    if response.status_code == 201:
        assert "/" not in response.json()["version"]["filename"]


def test_storage_keys_cannot_escape():
    with pytest.raises(ValueError, match="outside"):
        storage.table_path("../../etc")


@pytest.mark.parametrize(
    ("name", "content", "code"),
    [
        ("a.csv", pickle.dumps({"x": 1}, protocol=5), "format_mismatch"),
        ("a.pkl", pickle.dumps({"x": 1}), "unsupported_format"),
        ("a.csv", b"", "empty_file"),
        ("a.parquet", b"a,b\n1,2\n", "format_mismatch"),
        ("a.csv", b"\xff\xfe\xfa\n1", "invalid_encoding"),
    ],
)
def test_bad_uploads_leave_nothing_behind(api, name, content, code):
    before = len(list(get_settings().data_dir.glob("*/*")))
    error = api.refused(422, "POST", "/datasets", files={"file": (name, content)}, data={"name": "bad"})
    assert error["code"] == code
    assert api.ok("GET", "/datasets")["total"] == 0
    assert len(list(get_settings().data_dir.glob("*/*"))) == before
    assert api.ok("GET", "/audit-events")["items"][0]["action"] == "dataset.rejected"


def test_upload_size_limit(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"a,b\n" + b"1,2\n" * 700_000
    error = api.refused(413, "POST", "/datasets", files={"file": ("a.csv", big)})
    assert error["code"] == "limit_exceeded"

    # Without a declared length the stream itself is counted.
    def chunks():
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.csv"\r\n\r\n'
        yield from (big[i : i + 65536] for i in range(0, len(big), 65536))
        yield b"\r\n--b--\r\n"

    response = api.post(
        "/api/v1/datasets", content=chunks(), headers={"Content-Type": "multipart/form-data; boundary=b"}
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "limit_exceeded"


def test_strangers_cannot_make_the_server_store_a_body(api, monkeypatch):
    """The refusal must come before the body is read, not after."""

    def parse(*_args, **_kwargs):
        raise AssertionError("the body was parsed")

    monkeypatch.setattr("starlette.requests.Request.form", parse)
    versions = f"/api/v1/datasets/{uuid.uuid4()}/versions"
    for url, headers in (
        ("/api/v1/datasets", {}),
        (versions, {"Authorization": "Bearer dsk_wrong"}),
        (versions, {"Cookie": "ds_session=wrong"}),
    ):
        response = client().post(url, files={"file": ("a.csv", SMALL)}, headers=headers)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "unauthorized"


def test_only_a_few_files_are_parsed_at_once(api, monkeypatch):
    slots = datasets._slots()
    for _ in range(get_settings().concurrent_uploads):
        slots.acquire()
    wait = datasets._parsing_slot
    monkeypatch.setattr(datasets, "_parsing_slot", lambda: wait(0.01))
    try:
        assert api.refused(503, "POST", "/datasets", files={"file": ("a.csv", SMALL)})["code"] == "busy"
        assert api.ok("GET", "/datasets")["total"] == 0
    finally:
        for _ in range(get_settings().concurrent_uploads):
            slots.release()
    api.upload(SMALL)


def test_json_bodies_are_limited(api):
    api.refused(413, "PATCH", "/me", content=b"x" * (5 * 1024 * 1024))


def test_sql_injection_attempts_are_plain_text(api):
    api.upload(SMALL)
    for attack in ("' OR 1=1 --", "'; DROP TABLE datasets; --", "%' UNION SELECT * FROM users --"):
        assert api.ok("GET", "/datasets", params={"search": attack})["total"] == 0
        assert api.ok("GET", "/search", params={"q": attack}) == []
        api.refused(404, "GET", f"/datasets/{attack}")
    assert api.ok("GET", "/datasets")["total"] == 1


def test_rate_limits(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_attempts_per_minute", 3)
    other = client()
    body = {"email": "victim@example.com", "password": "guess"}
    for _ in range(3):
        other.refused(401, "POST", "/auth/login", json=body)
    response = other.post("/api/v1/auth/login", json=body)
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1


def test_errors_do_not_echo_input(api):
    error = api.refused(422, "POST", "/auth/register", json={"email": "x", "name": "n", "password": "short-pw"})
    assert "short-pw" not in str(error)


def test_unknown_routes_and_methods(api):
    assert api.refused(404, "GET", "/nothing")["code"] == "not_found"
    assert api.refused(405, "DELETE", "/me")["code"] == "method_not_allowed"


def test_security_headers(api):
    headers = api.get("/api/v1/me").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"].startswith("default-src 'none'")
    assert "access-control-allow-origin" not in api.get("/healthz", headers={"Origin": "https://evil.example"}).headers


def test_closed_registration(monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    body = {"email": "a@example.com", "name": "n", "password": PASSWORD}
    assert client().refused(403, "POST", "/auth/register", json=body)["code"] == "registration_closed"


def test_health():
    api = client()
    assert api.get("/healthz").json()["status"] == "ok"
    assert api.get("/readyz").json()["checks"] == {"database": "ok", "redis": "ok", "storage": "ok"}


def test_api_reference_loads_nothing_from_other_hosts(api):
    page = api.get("/api/v1/docs")
    assert page.status_code == 200
    assert "http://" not in page.text
    assert "https://" not in page.text
    policy = page.headers["content-security-policy"]
    assert "script-src 'self';" in policy
    for name in ("swagger-ui.css", "swagger-ui-bundle.js", "start.js"):
        assert f"/api/v1/docs/files/{name}" in page.text
        assert api.get(f"/api/v1/docs/files/{name}").status_code == 200
    assert api.get("/api/v1/docs/files/../main.py").status_code == 404
