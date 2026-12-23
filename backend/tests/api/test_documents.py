from __future__ import annotations

RULE = {"id": "rows", "type": "row_count", "min": 1}
SMALL = b"a,b\n1,x\n2,y\n"


def contract(api, name="c", **rule):
    return api.ok("POST", "/contracts", json={"name": name, "body": {"rules": [RULE | rule]}})


def test_contract_life_cycle(api):
    created = contract(api)
    assert created["latest"]["number"] == 1
    path = f"/contracts/{created['id']}"
    api.refused(409, "POST", "/contracts", json={"name": "C", "body": {"rules": [RULE]}})
    # Saving identical rules would only add noise to the history.
    api.refused(409, "POST", f"{path}/versions", json={"body": {"rules": [RULE]}})
    api.ok("POST", f"{path}/versions", json={"body": {"rules": [RULE | {"min": 5}]}, "note": "Stricter"})
    versions = api.ok("GET", f"{path}/versions")
    assert [(v["number"], v["body"]["rules"][0]["min"]) for v in versions] == [(2, 5), (1, 1)]
    assert api.ok("PATCH", path, json={"name": "renamed"})["name"] == "renamed"
    assert api.ok("GET", "/contracts/RENAMED")["id"] == created["id"]
    api.ok("DELETE", path)
    assert api.ok("GET", "/contracts")["total"] == 0
    api.refused(409, "POST", f"{path}/versions", json={"body": {"rules": [RULE]}})


def test_invalid_contract_explains_itself(api):
    error = api.refused(
        422, "POST", "/contracts",
        json={"name": "c", "body": {"rules": [{"id": "e", "type": "expression", "expression": "__import__('os')"}]}},
    )  # fmt: skip
    assert "Unknown function" in error["message"]


def test_policies(api):
    policies = api.ok("GET", "/policies")["items"]
    assert {p["name"]: p["is_default"] for p in policies} == {"Standard release": True, "Strict training gate": False}
    standard, strict = (next(p for p in policies if p["is_default"] is d) for d in (True, False))
    api.refused(409, "DELETE", f"/policies/{standard['id']}")
    assert api.ok("POST", f"/policies/{strict['id']}/default")["is_default"]
    assert [p["name"] for p in api.ok("GET", "/policies")["items"] if p["is_default"]] == ["Strict training gate"]
    api.ok("DELETE", f"/policies/{standard['id']}")
    api.refused(422, "POST", "/policies", json={"name": "bad", "body": {"min_score_block": 99, "min_score_warn": 1}})


def test_no_contract_is_a_warning_not_a_pass(api, work):
    api.upload(SMALL)
    work()
    a = api.ok("POST", "/analyses", json={"dataset": "data"})
    work()
    decision = api.ok("GET", f"/analyses/{a['id']}/decision")["decision"]
    assert decision["status"] == "WARNING"
    assert "No contract" in decision["warnings"][0]["message"]


def test_analysis_requests_are_checked(api, work):
    created = api.upload(SMALL)
    version = created["version"]["id"]
    api.refused(422, "POST", "/analyses", json={})
    api.refused(404, "POST", "/analyses", json={"dataset": "nope"})
    api.refused(404, "POST", "/analyses", json={"dataset": "data", "contract": "nope"})
    assert (
        api.refused(422, "POST", "/analyses", json={"dataset": "data", "kind": "drift"})["code"] == "reference_required"
    )
    assert (
        api.refused(422, "POST", "/analyses", json={"dataset": "data", "kind": "validation"})["code"]
        == "contract_required"
    )
    body = {"dataset": "data", "reference_version_id": version}
    assert api.refused(422, "POST", "/analyses", json=body)["code"] == "same_version"
    body = {"dataset": "data", "config": {"target_column": "zzz"}}
    assert api.refused(422, "POST", "/analyses", json=body)["code"] == "unknown_column"
    body = {"dataset": "data", "config": {"drift": {"alpha": 5}}}
    api.refused(422, "POST", "/analyses", json=body)
    api.refused(409, "GET", f"/analyses/{created['profile_analysis_id']}/report")


def test_release_settings(api, work):
    dataset = api.upload(SMALL)["dataset"]["id"]
    path = f"/datasets/{dataset}"
    api.refused(422, "PATCH", path, json={"target_column": "zzz"})
    api.refused(422, "PATCH", path, json={"name": None})
    assert api.ok("PATCH", path, json={"target_column": "b"})["target_column"] == "b"
    assert api.ok("PATCH", path, json={"target_column": None})["target_column"] is None
    # An unknown column at upload time must not leave a half-made dataset.
    api.refused(422, "POST", "/datasets", files={"file": ("n.csv", SMALL)}, data={"name": "n", "target_column": "zzz"})
    assert api.ok("GET", "/datasets")["total"] == 1
