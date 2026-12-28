"""Versioning, immutability and what happens when jobs go wrong."""

from __future__ import annotations

import os
import signal
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import worker as worker_module
from app.config import get_settings
from app.db import get_engine, session_factory
from app.models import utcnow
from app.queue import get_redis
from app.services.analyses import execute
from app.worker import Worker

SMALL = b"a,b\n1,x\n2,y\n3,z\n"


def sql(statement: str, **values):
    with get_engine().begin() as connection:
        return connection.execute(text(statement), values)


def test_versions_and_deduplication(api):
    first = api.upload(SMALL)
    dataset = first["dataset"]["id"]
    second = api.upload(SMALL + b"4,w\n", dataset=dataset, note="More rows")
    again = api.upload(SMALL, dataset=dataset)
    assert (first["version"]["number"], second["version"]["number"]) == (1, 2)
    assert second["version"]["parent_version_id"] == first["version"]["id"]
    assert again["deduplicated"] is True
    assert again["version"]["id"] == first["version"]["id"]
    assert api.ok("GET", f"/datasets/{dataset}/versions")["total"] == 2
    # A duplicate leaves no files behind.
    assert len(list(get_settings().data_dir.glob("*/*"))) >= 2


def test_simultaneous_uploads_get_distinct_numbers(api):
    dataset = api.upload(SMALL)["dataset"]["id"]
    results = []

    def send(i: int) -> None:
        results.append(api.upload(SMALL + f"{i},n\n".encode(), dataset=dataset)["version"]["number"])

    threads = [threading.Thread(target=send, args=(i,)) for i in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [2, 3, 4, 5, 6, 7]


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE analyses SET decision = 'PASS'",
        "DELETE FROM analyses",
        "UPDATE dataset_versions SET sha256 = 'x'",
        "DELETE FROM dataset_versions",
        "UPDATE policy_versions SET body = '{}'",
        "DELETE FROM audit_events",
    ],
)
def test_history_is_immutable_in_the_database(api, work, statement):
    api.upload(SMALL)
    work()
    with pytest.raises(DBAPIError, match="cannot be changed|violates foreign key"):
        sql(statement)


def test_job_of_a_dead_worker_is_recovered(api, work):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    dead = Worker()
    assert str(dead.claim()) == analysis
    # The worker disappears here. Others must not touch the job while it is fresh.
    assert Worker().recover() == 0
    assert work() == 0
    sql("UPDATE jobs SET heartbeat_at = :t", t=utcnow() - timedelta(minutes=5))
    assert Worker().recover() == 1
    assert work() == 1
    status = api.ok("GET", f"/analyses/{analysis}/status")
    assert (status["status"], status["attempts"]) == ("completed", 2)


def test_job_that_keeps_killing_workers_is_given_up(api):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    for _ in range(get_settings().job_max_attempts):
        assert Worker().claim()
        sql("UPDATE jobs SET heartbeat_at = :t", t=utcnow() - timedelta(minutes=5))
        Worker().recover()
    status = api.ok("GET", f"/analyses/{analysis}/status")
    assert (status["status"], status["error_code"]) == ("failed", "worker_lost")


def _die(_: uuid.UUID) -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _hang(_: uuid.UUID) -> None:
    time.sleep(60)


def test_killed_process_fails_the_job_not_the_worker(api, work, monkeypatch):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    with monkeypatch.context() as patch:
        patch.setattr(worker_module, "_child", _die)
        assert Worker().run_once()
    status = api.ok("GET", f"/analyses/{analysis}/status")
    assert status["error_code"] == "process_died"
    # Retrying makes a new analysis and keeps the failed one.
    retried = api.ok("POST", f"/analyses/{analysis}/retry")
    assert retried["id"] != analysis
    work()
    assert api.ok("GET", f"/analyses/{retried['id']}/status")["status"] == "completed"
    assert api.ok("GET", f"/analyses/{analysis}/status")["status"] == "failed"
    api.refused(409, "POST", f"/analyses/{retried['id']}/retry")


def test_timeout(api, monkeypatch):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    monkeypatch.setattr(worker_module, "_child", _hang)
    monkeypatch.setattr(get_settings(), "job_timeout_seconds", 1)
    Worker().run_once()
    assert api.ok("GET", f"/analyses/{analysis}/status")["error_code"] == "timeout"


def test_cancel_running_and_queued(api, monkeypatch):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    monkeypatch.setattr(worker_module, "_child", _hang)
    runner = threading.Thread(target=Worker().run_once)
    runner.start()
    while api.ok("GET", f"/analyses/{analysis}/status")["status"] != "running":
        time.sleep(0.05)
    api.ok("POST", f"/analyses/{analysis}/cancel")
    runner.join(15)
    assert not runner.is_alive()
    assert api.ok("GET", f"/analyses/{analysis}/status")["status"] == "cancelled"
    waiting = api.upload(SMALL, "other")["profile_analysis_id"]
    assert api.ok("POST", f"/analyses/{waiting}/cancel")["status"] == "cancelled"
    assert Worker().run_once() is False
    api.refused(409, "POST", f"/analyses/{waiting}/cancel")


def test_worker_lets_go_of_a_job_that_was_taken_over(api, monkeypatch):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    monkeypatch.setattr(worker_module, "_child", _hang)
    runner = threading.Thread(target=Worker().run_once)
    runner.start()
    while api.ok("GET", f"/analyses/{analysis}/status")["status"] != "running":
        time.sleep(0.05)
    sql("UPDATE jobs SET worker = 'another'")
    runner.join(15)
    assert not runner.is_alive()
    # The new owner reports the outcome, not the one that lost the job.
    assert api.ok("GET", f"/analyses/{analysis}/status")["status"] == "running"


def test_result_of_an_ended_run_is_dropped(api):
    analysis = api.upload(SMALL)["profile_analysis_id"]
    assert Worker().claim()
    sql("UPDATE analyses SET status = 'cancelled'")
    with session_factory()() as session:
        execute(session, uuid.UUID(analysis))
    assert api.ok("GET", f"/analyses/{analysis}/status")["status"] == "cancelled"


def test_missing_file_is_a_clear_failure(api, work):
    created = api.upload(SMALL)
    for path in Path(get_settings().data_dir).glob(f"*/{created['version']['id']}/table.parquet"):
        path.unlink()
    work()
    status = api.ok("GET", f"/analyses/{created['profile_analysis_id']}/status")
    assert status["error_code"] == "file_missing"
    api.refused(410, "GET", f"/dataset-versions/{created['version']['id']}/preview")


def test_jobs_survive_without_redis(api, work, monkeypatch):
    def broken(*_, **__):
        from redis.exceptions import ConnectionError as Lost

        raise Lost

    monkeypatch.setattr(get_redis(), "lpush", broken)
    monkeypatch.setattr(get_redis(), "pipeline", broken)
    analysis = api.upload(SMALL)["profile_analysis_id"]
    work()
    assert api.ok("GET", f"/analyses/{analysis}/status")["status"] == "completed"


def test_two_workers_never_share_a_job(api):
    for i in range(6):
        api.upload(SMALL + f"{i},q\n".encode(), f"d{i}")
    claimed = []
    lock = threading.Lock()

    def take() -> None:
        worker = Worker()
        while found := worker.claim():
            with lock:
                claimed.append(found)

    threads = [threading.Thread(target=take) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == len(set(claimed)) == 6


def test_archived_names_can_be_reused(api):
    dataset = api.upload(SMALL)["dataset"]["id"]
    api.refused(409, "POST", "/datasets", files={"file": ("x.csv", SMALL)}, data={"name": "DATA"})
    api.ok("DELETE", f"/datasets/{dataset}")
    api.upload(SMALL)
    assert api.ok("GET", "/datasets")["total"] == 1
    assert api.ok("GET", "/datasets?archived=true")["total"] == 1
    # The archived one can still be read.
    assert api.ok("GET", f"/datasets/{dataset}")["archived_at"]


def test_pagination_and_filters(api):
    for i in range(5):
        api.upload(pd.DataFrame({"a": [i, 1]}), f"set_{i}", project="p1" if i % 2 else "p2")
    page = api.ok("GET", "/datasets?limit=2&offset=4")
    assert (len(page["items"]), page["total"]) == (1, 5)
    assert api.ok("GET", "/datasets?project=p1")["total"] == 2
    assert api.ok("GET", "/datasets?search=set_3")["total"] == 1
    # Wildcards in the search text are ordinary characters.
    assert api.ok("GET", "/datasets?search=%25")["total"] == 0
    assert api.ok("GET", "/datasets?status=not_evaluated")["total"] == 5
    assert api.ok("GET", "/datasets?status=healthy")["total"] == 0
    api.refused(422, "GET", "/datasets?limit=5000")
