"""Erasing, restoring, following a dataset over time, and turning findings into rules and repairs."""

from __future__ import annotations

import os
import time
import uuid

import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from benchmarks.generator import make_clean
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import cleanup
from app.config import get_settings
from app.db import get_engine
from app.worker import Worker

from .conftest import BACKEND, PASSWORD, client

SMALL = b"a,b\n1,x\n2,y\n3,z\n"


def folders():
    return {str(p.relative_to(get_settings().data_dir)) for p in get_settings().data_dir.glob("*/*")}


def count(table: str) -> int:
    with get_engine().connect() as connection:
        return connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()  # noqa: S608


@pytest.fixture
def analysed(api, work, clean_frame):
    """Two versions, one of them compared with the other."""
    first = api.upload(clean_frame, "customers", target_column="churned")
    dataset = first["dataset"]["id"]
    api.ok("PATCH", f"/datasets/{dataset}", json={"baseline_version_id": first["version"]["id"]})
    second = api.upload(make_clean(800, np.random.default_rng(2), 5000), dataset=dataset)
    work()
    run = api.ok("POST", "/analyses", json={"dataset": dataset})
    work()
    return dataset, first["version"]["id"], second["version"]["id"], run["id"]


# ------------------------------------------------------------------ erasure


def test_erasing_removes_everything_and_leaves_a_record(api, work, analysed):
    dataset, first, _, _ = analysed
    with get_engine().connect() as connection:
        before = set(connection.execute(text("SELECT storage_key FROM dataset_versions")).scalars())
    assert folders() >= before
    other = api.upload(SMALL, "other")
    # Another dataset was compared with a version of the one that goes.
    api.ok("PATCH", f"/datasets/{other['dataset']['id']}", json={"baseline_version_id": first})
    api.ok("POST", "/analyses", json={"dataset": "other"})
    work()
    preview = api.ok("GET", f"/datasets/{dataset}/erasure")
    assert (preview["versions"], preview["analyses"], preview["analyses_of_other_datasets"]) == (2, 1, 1)

    assert (
        "does not match" in api.refused(409, "POST", f"/datasets/{dataset}/erasure", json={"confirm": "x"})["message"]
    )
    assert folders() >= before
    assert api.ok("POST", f"/datasets/{dataset}/erasure", json={"confirm": "customers"}) == preview

    api.refused(404, "GET", f"/datasets/{dataset}")
    assert (count("datasets"), count("dataset_versions"), folders() & before) == (1, 1, set())
    assert api.ok("GET", "/analyses?include_profiles=true")["total"] == 1  # The profile of the other dataset.
    assert api.ok("GET", "/datasets/other")["baseline_version_id"] is None
    record = api.ok("GET", "/audit-events")["items"][0]
    assert (record["action"], record["summary"]) == (
        "dataset.erased", "Erased 'customers' for good: 2 versions and 2 analyses.",
    )  # fmt: skip
    # The name is free again.
    api.upload(SMALL, "customers")


def test_only_owners_of_the_workspace_erase(api, signup, analysed):
    dataset = analysed[0]
    member = {"email": "ed@example.com", "name": "Ed", "role": "editor", "password": PASSWORD}
    api.ok("POST", "/workspace/members", json=member)
    editor = client()
    editor.ok("POST", "/auth/login", json={"email": "ed@example.com", "password": PASSWORD})
    for caller, status in ((editor, 403), (signup("b@example.com", "Elsewhere"), 404)):
        caller.refused(status, "GET", f"/datasets/{dataset}/erasure")
        caller.refused(status, "POST", f"/datasets/{dataset}/erasure", json={"confirm": "customers"})
    assert count("dataset_versions") == 2


def test_a_running_analysis_blocks_erasure(api, analysed):
    dataset = analysed[0]
    api.ok("POST", "/analyses", json={"dataset": dataset})
    assert Worker().claim()
    error = api.refused(409, "POST", f"/datasets/{dataset}/erasure", json={"confirm": "customers"})
    assert "running" in error["message"]
    assert count("dataset_versions") == 2


def test_the_database_only_deletes_inside_an_erasure(analysed):
    with get_engine().begin() as connection:
        connection.execute(text("SET LOCAL datasentinel.erase = 'on'"))
        with pytest.raises(DBAPIError, match="cannot be changed"), connection.begin_nested():
            connection.execute(text("UPDATE analyses SET decision = 'PASS'"))
        with pytest.raises(DBAPIError, match="cannot be changed"), connection.begin_nested():
            connection.execute(text("DELETE FROM audit_events"))
    # The permission ends with its transaction, also on a reused connection.
    with pytest.raises(DBAPIError, match="cannot be changed"), get_engine().begin() as connection:
        connection.execute(text("DELETE FROM analyses"))


def test_cleanup_finds_only_old_folders_without_a_version(api, capsys):
    api.upload(SMALL)
    root = get_settings().data_dir
    kept = folders()
    workspace = root / str(uuid.uuid4())
    old, new = workspace / str(uuid.uuid4()), workspace / str(uuid.uuid4())
    for folder in (old, new):
        folder.mkdir(parents=True)
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    for name in kept:
        os.utime(root / name, (time.time() - 2 * 86400,) * 2)
    known = {str(p) for p in cleanup.orphans()}
    assert str(old.resolve()) in known
    assert str(new.resolve()) not in known
    assert cleanup.main(["--delete"]) == 0
    assert not old.exists()
    assert new.exists()
    assert (root / api.ok("GET", "/datasets")["items"][0]["id"]).exists() is False
    with get_engine().connect() as connection:
        stored = connection.execute(text("SELECT storage_key FROM dataset_versions")).scalar_one()
    assert (root / stored / "table.parquet").is_file()


# ------------------------------------------------------------------ restore


def test_archived_items_can_be_restored(api, analysed):
    dataset = analysed[0]
    api.ok("DELETE", f"/datasets/{dataset}")
    assert api.ok("GET", "/datasets?archived=true")["total"] == 1
    assert api.ok("POST", f"/datasets/{dataset}/restore")["archived_at"] is None
    assert api.ok("GET", "/datasets")["total"] == 1
    # Unless the name was taken in the meantime.
    api.ok("DELETE", f"/datasets/{dataset}")
    api.upload(SMALL, "customers")
    assert "already exists" in api.refused(409, "POST", f"/datasets/{dataset}/restore")["message"]

    contract = api.ok("POST", f"/dataset-versions/{analysed[1]}/contract-draft")["id"]
    api.ok("DELETE", f"/contracts/{contract}")
    assert api.ok("POST", f"/contracts/{contract}/restore")["archived_at"] is None
    policy = api.ok("POST", "/policies", json={"name": "Mine"})["id"]
    api.ok("DELETE", f"/policies/{policy}")
    assert api.ok("POST", f"/policies/{policy}/restore")["archived_at"] is None


# ------------------------------------------------- the same bytes, read again


def test_a_file_can_be_read_again_with_other_options(api):
    """A wrong delimiter used to be final: the corrected upload counted as a duplicate."""
    data = b"a;b,c\n1;2,x\n3;4,y\n5;6,z\n"
    wrong = api.upload(data, delimiter=",")
    dataset = wrong["dataset"]["id"]
    right = api.upload(data, dataset=dataset, delimiter=";")
    assert (right["deduplicated"], right["version"]["number"]) == (False, 2)
    assert [c["name"] for c in right["version"]["ingest"]["columns"]] == ["a", "b,c"]
    assert api.upload(data, dataset=dataset, delimiter=";")["deduplicated"] is True
    # Detecting the delimiter ends at the same reading, so it is the same version.
    assert api.upload(data, dataset=dataset)["version"]["id"] == wrong["version"]["id"]


def test_a_label_column_is_kept_as_text(api):
    data = b"id,label\n1,None\n2,1.0\n3,True\n4,\n"
    first = api.upload(data)
    kept = api.upload(data, dataset=first["dataset"]["id"], text_columns=["label", " "])
    assert (kept["deduplicated"], kept["version"]["number"]) == (False, 2)
    rows = api.ok("GET", f"/dataset-versions/{kept['version']['id']}/preview")["rows"]
    assert [r["label"] for r in rows] == ["None", "1.0", "True", None]


def test_migration_describes_stored_files_and_can_be_undone(api):
    version = api.upload(SMALL, delimiter=",")["version"]
    config = Config(str(BACKEND / "alembic.ini"), attributes={"configure_logger": False})
    command.downgrade(config, "0001")
    try:
        with pytest.raises(DBAPIError, match="cannot be changed"), get_engine().begin() as connection:
            connection.execute(text("UPDATE dataset_versions SET sha256 = 'x'"))
    finally:
        command.upgrade(config, "head")
    again = api.upload(SMALL, dataset=version["dataset_id"])
    assert (again["deduplicated"], again["version"]["id"]) == (True, version["id"])


# ------------------------------------------------------------------ history


def test_history_follows_versions_and_one_column(api, analysed):
    dataset, _, second, run = analysed
    h = api.ok("GET", f"/datasets/{dataset}/history?column=income")
    assert [p["number"] for p in h["points"]] == [1, 2]
    assert (h["points"][0]["analysis_id"], h["points"][1]["analysis_id"]) == (None, run)
    assert set(h["points"][1]["dimensions"]) >= {"completeness", "statistical_stability"}
    assert h["points"][1]["drift"] == "no_significant_drift"
    assert [s["number"] for s in h["series"]] == [1, 2]
    assert h["series"][0]["low"] < h["series"][0]["median"] < h["series"][0]["high"]
    region = api.ok("GET", f"/datasets/{dataset}/history?column=region")["series"][1]
    assert (region["median"], region["top_value"]) == (None, "north")
    assert api.ok("GET", f"/datasets/{dataset}/history?column=nope")["series"] == []
    assert second in [p["version_id"] for p in h["points"]]


# ----------------------------------------------------- from finding to action


def test_a_rule_can_be_added_or_replaced_alone(api, analysed):
    contract = api.ok("POST", f"/dataset-versions/{analysed[1]}/contract-draft")
    rules = len(contract["latest"]["body"]["rules"])
    rule = {"id": "range.income", "type": "value_range", "column": "income", "min": 0, "max": 500000}
    changed = api.ok("POST", f"/contracts/{contract['id']}/rules", json={"rule": rule})
    assert (changed["latest"]["number"], len(changed["latest"]["body"]["rules"])) == (2, rules)
    stored = next(r for r in changed["latest"]["body"]["rules"] if r["id"] == "range.income")
    assert stored["max"] == 500000
    added = api.ok("POST", f"/contracts/{contract['id']}/rules", json={"rule": rule | {"id": "new"}, "note": "Why"})
    assert (len(added["latest"]["body"]["rules"]), added["latest"]["note"]) == (rules + 1, "Why")
    assert (
        "Nothing changed"
        in api.refused(409, "POST", f"/contracts/{contract['id']}/rules", json={"rule": rule})["message"]
    )
    api.refused(422, "POST", f"/contracts/{contract['id']}/rules", json={"rule": rule | {"min": 9e9}})


def test_cleaning_plan_and_first_steps(api, work, clean_frame):
    assert api.ok("GET", "/overview")["setup"] == dict.fromkeys(
        ["dataset", "contract", "baseline", "analysis", "api_key"], False
    )
    clean_frame.loc[:20, "income"] = -999
    version = api.upload(clean_frame, "raw")["version"]["id"]
    api.refused(409, "GET", f"/dataset-versions/{version}/cleaning")
    work()
    plan = api.ok("GET", f"/dataset-versions/{version}/cleaning")
    assert [(s["column"], s["affected"]) for s in plan["steps"] if s["active"]] == [("income", 21)]
    compile(plan["script"], "clean.py", "exec")
    assert api.ok("GET", "/overview")["setup"]["dataset"] is True


def test_a_profile_of_an_older_release_is_measured_again(api, work, analysed):
    dataset, _, second, _ = analysed
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE dataset_versions SET profile = profile - 'version' - 'relationships'"))
    assert api.ok("GET", f"/dataset-versions/{second}/profile")["profile"]["relationships"] is None
    api.ok("POST", "/analyses", json={"dataset": dataset})
    work()
    assert api.ok("GET", f"/dataset-versions/{second}/profile")["profile"]["relationships"]["columns"]


def test_a_failed_run_tells_where_it_stopped(api, work, analysed):
    dataset, first, _, _ = analysed
    with get_engine().connect() as connection:
        key = connection.execute(
            text("SELECT storage_key FROM dataset_versions WHERE id = :v"), {"v": first}
        ).scalar_one()
    path = get_settings().data_dir / key / "table.parquet"
    path.write_bytes(path.read_bytes()[:-100] + b"x" * 96 + b"PAR1")  # Damage the reference on disk.
    run = api.ok("POST", "/analyses", json={"dataset": dataset, "kind": "drift"})
    work()
    assert api.ok("GET", f"/analyses/{run['id']}/status")["status"] == "failed"


# ------------------------------------------------------------- trusted rows


def test_a_swapped_label_is_blocked_and_every_bad_row_can_be_listed(api, work):
    good = "id,label\n" + "\n".join(f"{i},{'a' if i % 2 else 'b'}" for i in range(1, 101)) + "\n"
    first = api.upload(good.encode(), "labels")
    dataset, trusted = first["dataset"]["id"], first["version"]["id"]
    rule = {"id": "kept", "type": "matches_reference", "key": ["id"], "columns": ["label"], "severity": "critical"}
    contract = api.ok("POST", "/contracts", json={"name": "labels", "body": {"rules": [rule]}})
    api.ok("PATCH", f"/datasets/{dataset}", json={"baseline_version_id": trusted, "contract_id": contract["id"]})

    def gate(**body):
        run = api.ok("POST", "/analyses", json={"dataset": dataset, **body})["id"]
        work()
        return run, api.ok("GET", f"/analyses/{run}/decision")["decision"]["status"]

    # The trusted version agrees with itself, although there is nothing to compare it with.
    run, status = gate(dataset_version_id=trusted)
    assert status != "BLOCK"
    assert api.ok("GET", f"/analyses/{run}/rules/kept/rows")["total"] == 0

    lines = good.splitlines()
    for i in range(10, 30):
        lines[i] = lines[i].replace(",a", ",x").replace(",b", ",a").replace(",x", ",b")
    api.upload("\n".join(lines).encode(), dataset=dataset)
    run, status = gate()
    assert status == "BLOCK"
    page = api.ok("GET", f"/analyses/{run}/rules/kept/rows", params={"limit": 15})
    assert (page["rows"], page["total"]) == (list(range(10, 25)), 20)
    rest = api.ok("GET", f"/analyses/{run}/rules/kept/rows", params={"limit": 15, "offset": 15})
    assert rest["rows"] == list(range(25, 30))
    assert api.get(f"/api/v1/analyses/{run}/rules/other/rows").status_code == 404


def test_the_label_check_runs_when_asked_and_reaches_the_report(api, work):
    rng = np.random.default_rng(3)
    kind = rng.integers(0, 2, 240)
    label = kind.copy()
    label[[10, 70, 150]] ^= 1
    rows = "\n".join(
        f"{k * 6 + e:.3f},{'yes' if y else 'no'}" for k, e, y in zip(kind, rng.normal(size=240), label, strict=True)
    )
    dataset = api.upload(f"size,answer\n{rows}\n".encode(), "answers")["dataset"]["id"]

    def run(**config):
        made = api.ok("POST", "/analyses", json={"dataset": dataset, "config": {"target_column": "answer", **config}})
        work()
        return made["id"], api.ok("GET", f"/analyses/{made['id']}")["result"]

    assert run()[1]["labels"] is None
    analysis, result = run(check_labels=True)
    assert {x["row"] for x in result["labels"]["listed"]} == {11, 71, 151}
    assert any("probably wrong" in f["message"] for f in result["decision"]["warnings"])
    for kind in ("markdown", "html"):
        text = api.get(f"/api/v1/analyses/{analysis}/report?format={kind}").text
        assert "Rows like it say" in text
