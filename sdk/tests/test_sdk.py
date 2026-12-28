"""The SDK and CLI are tested against the real application and worker.

Requests travel through the ASGI app in this process, so nothing is mocked.
Run from the repository root with the server package installed:

    pytest sdk/tests
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import httpx
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.main import app  # noqa: E402
from app.worker import Worker  # noqa: E402
from benchmarks.generator import make_clean  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests.api.conftest import api, clean, database, signup  # noqa: E402, F401

from datasentinel import AnalysisFailed, ApiError, DataSentinel, DataSentinelError, cli  # noqa: E402


class InProcess(httpx.BaseTransport):
    def __init__(self) -> None:
        self.app = TestClient(app, raise_server_exceptions=False)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.app.request(
            request.method, str(request.url), headers=dict(request.headers), content=request.read()
        )
        return httpx.Response(response.status_code, headers=response.headers, content=response.content)


@pytest.fixture
def worker(database):  # noqa: F811
    """A live worker, as in production."""
    running = Worker()

    def loop() -> None:
        while not running.stopping:
            if not running.run_once():
                stop.wait(0.05)

    stop = threading.Event()
    thread = threading.Thread(target=loop)
    thread.start()
    yield running
    running.stop()
    stop.set()
    thread.join()


@pytest.fixture
def key(api, worker):  # noqa: F811
    return api.ok("POST", "/api-keys", json={"name": "sdk"})["key"]


@pytest.fixture
def client(key):
    with DataSentinel("http://testserver", key, transport=InProcess()) as c:
        yield c


@pytest.fixture
def files(tmp_path):
    rng = np.random.default_rng(4)
    make_clean(900, rng).to_csv(tmp_path / "train.csv", index=False)
    good = make_clean(900, rng, 5000)
    good.to_csv(tmp_path / "good.csv", index=False)
    drifted = good.assign(income=good["income"] * 1.5)
    drifted.to_csv(tmp_path / "drifted.csv", index=False)
    good.assign(age=-5).to_csv(tmp_path / "bad.csv", index=False)
    return tmp_path


def test_readme_workflow(client, files):
    dataset = client.datasets.upload(files / "train.csv")
    assert (dataset.name, dataset.version_count) == ("train", 1)
    profile = client.profile(dataset.id)
    assert profile.row_count == 900
    assert profile.columns["income"]["numeric"]["mean"] > 0

    contract = client.contracts.draft(dataset.uploaded_version.id, "production_contract")
    report = client.validate(dataset_id=dataset.id, contract="production_contract")
    assert report.status == "completed"
    assert report.failed_rules == []

    client.datasets.update(dataset.id, contract_id=contract.id, baseline_version_id=dataset.uploaded_version.id)
    second = client.datasets.upload(files / "drifted.csv", "train")
    assert second.uploaded_version.number == 2
    assert client.compare(dataset.id).drifted_features == ["income"]
    decision = client.quality_gate(dataset_id=dataset.id)
    assert decision.status == "WARNING"
    assert decision.ok
    assert any("income" in w.message for w in decision.warnings)
    assert "# Data quality report" in client.analyses.report(decision.analysis_id)
    assert [v.number for v in client.datasets.versions("train")] == [2, 1]
    assert client.datasets.list()[0].status == "attention"
    assert client.policies.list()[0].version == 1
    assert len(client.analyses.list(dataset_id=dataset.id)) == 3


def test_contract_save_is_idempotent(client):
    rules = [{"id": "rows", "type": "row_count", "min": 1, "severity": "high"}]
    first = client.contracts.save("c", rules)
    assert client.contracts.save("c", rules).version == first.version == 1
    assert client.contracts.save("c", [rules[0] | {"min": 2}]).version == 2


def test_from_finding_to_repair(client, api, files):  # noqa: F811
    """The new shortcuts: history, repair script, a single rule, restore and erase."""
    rows = (files / "train.csv").read_text().splitlines()
    (files / "raw.csv").write_text("\n".join([*rows, *rows[1:6]]) + "\n")
    first = client.datasets.upload(files / "raw.csv", "people")
    client.profile(first.id)
    plan = client.datasets.cleaning_plan("people")
    assert [s["affected"] for s in plan.steps] == [5]
    assert "drop_duplicates" in plan.script
    client.datasets.upload(files / "drifted.csv", "people")
    client.profile(first.id)
    history = client.datasets.history("people", column="income")
    assert [p["number"] for p in history["points"]] == [1, 2]
    assert history["series"][1]["median"] > history["series"][0]["median"]

    client.contracts.save("people", [{"id": "rows", "type": "row_count", "min": 1, "severity": "high"}])
    rule = {"id": "income", "type": "value_range", "column": "income", "min": 0, "severity": "high"}
    assert (client.contracts.add_rule("people", rule).version, len(client.contracts.get("people").rules)) == (2, 2)

    client.datasets.archive("people")
    assert client.datasets.restore(first.id).name == "people"
    with pytest.raises(ApiError, match="role"):
        client.datasets.erase("people", confirm="people")  # An editor's key is not enough.
    owner = api.ok("POST", "/api-keys", json={"name": "owner", "role": "owner"})["key"]
    with DataSentinel("http://testserver", owner, transport=InProcess()) as c:
        assert c.datasets.erase("people", confirm="people")["versions"] == 2
        assert c.datasets.list() == []


def test_changed_relationships(client, files):
    import pandas as pd

    frame = pd.read_csv(files / "good.csv")
    frame["monthly_charges"] = np.random.default_rng(0).permutation(frame["monthly_charges"])
    frame.to_csv(files / "shuffled.csv", index=False)
    first = client.datasets.upload(files / "train.csv", "s")
    client.datasets.update("s", baseline_version_id=first.uploaded_version.id)
    client.datasets.upload(files / "shuffled.csv", "s")
    analysis = client.compare("s")
    assert analysis.drifted_features == []
    pairs = [{r["a"], r["b"]} for r in analysis.changed_relationships]
    assert {"monthly_charges", "plan"} in pairs
    decision = client.quality_gate("s")
    assert decision.in_plain_words[0].startswith("You can use this version, but")


def test_errors(client, key, files, monkeypatch):
    with pytest.raises(ApiError) as error:
        client.datasets.get("ghost")
    assert (error.value.status, error.value.code) == (404, "not_found")
    assert error.value.request_id
    with pytest.raises(DataSentinelError, match="no file"):
        client.datasets.upload("missing.csv")
    monkeypatch.delenv("DATASENTINEL_API_KEY", raising=False)
    with pytest.raises(DataSentinelError, match="No API key"):
        DataSentinel()


def test_failed_analysis_raises(client, files):
    from app.config import get_settings

    dataset = client.datasets.upload(files / "train.csv")
    client.profile(dataset.id)
    for stored in Path(get_settings().data_dir).glob(f"*/{dataset.uploaded_version.id}/table.parquet"):
        stored.unlink()
    with pytest.raises(AnalysisFailed, match="no longer available") as error:
        client.quality_gate(dataset.id)
    assert error.value.status == "failed"


# ---- command line


@pytest.fixture
def run(key, monkeypatch, capsys):
    monkeypatch.setenv("DATASENTINEL_API_KEY", key)
    original = DataSentinel.__init__
    monkeypatch.setattr(
        DataSentinel,
        "__init__",
        lambda self, api_url=None, **k: original(self, "http://testserver", transport=InProcess()),
    )

    def call(*args: object) -> tuple[int, str, str]:
        code = cli.main([str(a) for a in args])
        out = capsys.readouterr()
        return code, out.out, out.err

    return call


def test_cli_journey(run, files):
    code, out, _ = run("upload", files / "train.csv", "--name", "customers", "--target", "churned")
    assert code == 0
    assert "customers v1" in out
    assert "already stored" in run("upload", files / "train.csv", "--name", "customers")[1]
    code, out, _ = run("profile", "customers")
    assert code == 0
    assert "monthly_charges" in out

    contract = files / "contract.yaml"
    contract.write_text(
        "name: production_contract\nrules:\n"
        "  - {id: age_range, type: value_range, column: age, min: 0, max: 120, severity: critical}\n"
        "  - {id: enough_rows, type: row_count, min: 100}\n"
    )
    assert run("contract-push", contract)[1] == "production_contract v1, 2 rules\n"
    assert "age_range" in run("contract-pull", "production_contract")[1]

    assert run("validate", "customers", "--contract", "production_contract")[0] == 0
    # Without a reference the gate can pass, but it must say what it did not look at.
    code, out, _ = run("gate", "customers", "--contract", "production_contract")
    assert (code, "Ignored by the policy" in out, "No reference dataset was compared." in out) == (0, True, True)
    code, out, _ = run(
        "gate", "customers", "--file", files / "good.csv", "--reference", 1, "--contract", "production_contract"
    )
    assert code == 0, out
    assert out.startswith("PASS")

    gate = ("gate", "customers", "--file", files / "drifted.csv", "--reference", 1, "--contract", "production_contract")
    code, out, _ = run(*gate, "--report", files / "r.md")
    assert (code, out[:7]) == (0, "WARNING")
    assert "income" in (files / "r.md").read_text()
    assert run(*gate, "--fail-on-warning")[0] == 3

    code, out, _ = run("gate", "customers", "--file", files / "bad.csv", "--contract", "production_contract", "--json")
    assert code == 1
    decision = json.loads(out)
    assert decision["decision"]["status"] == "BLOCK"
    assert run("validate", "customers", "--contract", "production_contract")[0] == 1
    assert run("drift", "customers", "--reference", 1, "--version", 3)[1].startswith("significant drift: 1 of")
    assert run("compare", "customers", "--reference", 1, "--version", 2)[0] == 0
    assert run("report", decision["analysis_id"], "--format", "html", "--output", files / "r.html")[0] == 0
    assert "customers" in run("datasets")[1]

    code, out, _ = run("history", "customers")
    assert (code, out.count("\n"), "significant drift" in out) == (0, 5, True)
    assert "v3" in run("history", "customers", "--column", "income")[1]
    assert run("history", "customers", "--column", "ghost")[0] == 4
    code, out, _ = run("clean", "customers", "--output", files / "clean.py")
    assert (code, "Wrote" in out) == (0, True)
    compile((files / "clean.py").read_text(), "clean.py", "exec")


def test_cli_failures(run, files, capsys):
    code, _, err = run("profile", "ghost")
    assert (code, "not found" in err) == (4, True)
    assert run("upload", files / "nope.csv")[0] == 4
    assert run("validate", "x", "--version", 9)[0] == 4
    broken = files / "c.yaml"
    broken.write_text("rules: [")
    assert run("contract-push", broken)[0] == 4
    with pytest.raises(SystemExit) as stop:
        cli.main(["gate"])
    assert stop.value.code == 2


def test_unreachable_server(monkeypatch, capsys):
    monkeypatch.setenv("DATASENTINEL_API_KEY", "dsk_x")
    monkeypatch.setattr("time.sleep", lambda _: None)
    assert cli.main(["--url", "http://127.0.0.1:9", "datasets"]) == 4
    assert "Cannot reach" in capsys.readouterr().err
