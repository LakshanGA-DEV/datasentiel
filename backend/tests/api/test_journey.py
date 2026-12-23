"""Upload, profile, validate, compare, decide and report through the HTTP API."""

from __future__ import annotations

import numpy as np
import pytest
from benchmarks.generator import make_clean, make_sample


@pytest.fixture
def prepared(api, work, clean_frame):
    """A dataset with a baseline version, a contract drafted from it and a second version."""
    first = api.upload(clean_frame, "customers", target_column="churned")
    dataset = first["dataset"]["id"]
    assert work() == 1
    contract = api.ok("POST", f"/dataset-versions/{first['version']['id']}/contract-draft?name=production_contract")
    api.ok(
        "PATCH",
        f"/datasets/{dataset}",
        json={"contract_id": contract["id"], "baseline_version_id": first["version"]["id"]},
    )

    def add(frame):
        version = api.upload(frame, "customers", dataset=dataset)
        work()
        return version["version"]["id"]

    return dataset, add


def analyse(api, work, **body):
    queued = api.ok("POST", "/analyses", json=body)
    assert queued["status"] == "queued"
    work()
    return api.ok("GET", f"/analyses/{queued['id']}")


@pytest.mark.parametrize(
    ("kind", "expected"), [("clean", "PASS"), ("numeric_shift", "WARNING"), ("duplicate_rows", "BLOCK")]
)
def test_full_journey(api, work, prepared, kind, expected):
    dataset, add = prepared
    frame = make_clean(800, np.random.default_rng(9), 5000) if kind == "clean" else make_sample(kind, 800, 1).frame
    add(frame)
    a = analyse(api, work, dataset="customers")
    assert a["status"] == "completed", a["error_message"]
    assert a["decision"] == expected, a["result"]["decision"]
    assert a["contract"]["name"] == "production_contract"
    assert a["reference"]["number"] == 1
    assert a["dataset"]["number"] == 2

    decision = api.ok("GET", f"/analyses/{a['id']}/decision")
    assert decision["decision"]["status"] == expected
    assert decision["policy"]["name"] == "Standard release"
    assert decision["config"]["drift"]["psi_significant"] == 0.25

    for name, media in (("html", "text/html"), ("markdown", "text/markdown"), ("json", "application/json")):
        report = api.get(f"/api/v1/analyses/{a['id']}/report?format={name}&download=true")
        assert report.status_code == 200
        assert report.headers["content-type"].startswith(media)
        assert "attachment" in report.headers["content-disposition"]
        assert "sandbox" in report.headers["content-security-policy"]

    listed = api.ok("GET", f"/datasets/{dataset}")
    assert listed["status"] == {"PASS": "healthy", "WARNING": "attention", "BLOCK": "blocked"}[expected]
    overview = api.ok("GET", "/overview")
    assert overview["analyses"]["total"] == 1
    assert overview["trend"][0]["quality_score"] == a["quality_score"]
    assert api.ok("GET", "/notifications")["unread"] == (0 if expected == "PASS" else 1)


def test_same_request_gives_the_same_decision(api, work, prepared):
    _, add = prepared
    version = add(make_sample("multiple", 800, 2).frame)
    first, second = (analyse(api, work, dataset_version_id=version) for _ in range(2))
    assert first["id"] != second["id"]
    assert first["decision_hash"] == second["decision_hash"]


def test_partial_analyses_only_run_their_stage(api, work, prepared):
    _, add = prepared
    add(make_sample("clean", 800, 1).frame)
    validation = analyse(api, work, dataset="customers", kind="validation")["result"]
    assert validation["validation"]
    assert validation["drift"] is None
    assert validation["anomalies"] is None
    drift = analyse(api, work, dataset="customers", kind="drift")["result"]
    assert drift["drift"]
    assert drift["validation"] is None
    anomalies = analyse(api, work, dataset="customers", kind="anomalies")["result"]
    assert anomalies["anomalies"]
    assert anomalies["drift"] is None


def test_status_is_reset_by_a_new_version(api, work, prepared):
    """An old PASS must not vouch for a file nobody has checked."""
    dataset, add = prepared
    add(make_clean(800, np.random.default_rng(9), 5000))
    analyse(api, work, dataset="customers")
    assert api.ok("GET", f"/datasets/{dataset}")["status"] == "healthy"
    add(make_sample("invalid_values", 800, 3).frame)
    assert api.ok("GET", f"/datasets/{dataset}")["status"] == "not_evaluated"


def test_old_analyses_keep_their_contract_version(api, work, prepared):
    _, add = prepared
    add(make_sample("clean", 800, 1).frame)
    before = analyse(api, work, dataset="customers")
    contract = api.ok("GET", "/contracts/production_contract")
    rules = [
        *contract["latest"]["body"]["rules"],
        {"id": "extra", "type": "row_count", "min": 10_000, "severity": "critical"},
    ]
    updated = api.ok(
        "POST", f"/contracts/{contract['id']}/versions", json={"body": {"rules": rules}, "note": "Need more rows"}
    )
    assert updated["latest"]["number"] == 2
    after = analyse(api, work, dataset="customers")
    assert (before["contract"]["number"], after["contract"]["number"]) == (1, 2)
    assert (before["decision"], after["decision"]) == ("PASS", "BLOCK")
    assert api.ok("GET", f"/analyses/{before['id']}")["result"] == before["result"]
    history = api.ok("GET", f"/contracts/{contract['id']}/analyses")
    assert [h["id"] for h in history["items"]] == [after["id"], before["id"]]


def test_lineage_graph(api, work, prepared):
    dataset, add = prepared
    version = add(make_sample("clean", 800, 1).frame)
    a = analyse(api, work, dataset="customers")
    link = api.ok(
        "POST", f"/dataset-versions/{version}/links", json={"kind": "model", "name": "churn-v7", "uri": "mlflow:/7"}
    )
    graph = api.ok("GET", f"/datasets/{dataset}/lineage")
    edges = {(e["relation"], e["target"]) for e in graph["edges"]}
    assert ("next version", version) in edges
    assert ("reference for", a["id"]) in edges
    assert ("used by", link["id"]) in edges
    known = {n["id"] for n in graph["nodes"]}
    assert all(e["source"] in known and e["target"] in known for e in graph["edges"])
    api.ok("DELETE", f"/lineage-links/{link['id']}")
    assert len(api.ok("GET", f"/datasets/{dataset}/lineage")["nodes"]) == len(known) - 1


def test_samples_are_real_datasets(api, work):
    created = api.ok("POST", "/samples")
    assert [d["name"] for d in created] == ["Sample customers", "Sample orders"]
    assert work() == 5
    a = analyse(api, work, dataset="Sample customers", kind="drift")
    assert a["status"] == "completed"
    api.refused(409, "POST", "/samples")


def test_preview_and_profile(api, work, clean_frame):
    version = api.upload(clean_frame)["version"]["id"]
    api.refused(409, "GET", f"/dataset-versions/{version}/profile")
    work()
    profile = api.ok("GET", f"/dataset-versions/{version}/profile")["profile"]
    assert profile["row_count"] == 800
    page = api.ok("GET", f"/dataset-versions/{version}/preview?limit=2&offset=799")
    assert len(page["rows"]) == 1
    assert page["total_rows"] == 800
