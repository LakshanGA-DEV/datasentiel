"""API tests run against real PostgreSQL and Redis, not stand-ins.

Set DS_TEST_DATABASE_URL and DS_TEST_REDIS_URL to use other servers.
"""

from __future__ import annotations

import io
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

os.environ["DS_DATABASE_URL"] = os.environ.get(
    "DS_TEST_DATABASE_URL", "postgresql+psycopg://datasentinel:datasentinel@localhost:5432/datasentinel_test"
)
os.environ["DS_REDIS_URL"] = os.environ.get("DS_TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["DS_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["DS_UPLOADS_PER_MINUTE"] = "100000"
os.environ["DS_LOGIN_ATTEMPTS_PER_MINUTE"] = "100000"
os.environ["DS_LOG_LEVEL"] = "ERROR"

from alembic import command
from alembic.config import Config
from benchmarks.generator import make_clean
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import get_settings
from app.db import get_engine
from app.main import app
from app.queue import get_redis
from app.worker import Worker

BACKEND = Path(__file__).resolve().parents[2]
PASSWORD = "correct-horse-battery"


@pytest.fixture(scope="session", autouse=True)
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Build the schema with the real migrations."""
    os.environ["DS_DATA_DIR"] = str(tmp_path_factory.mktemp("store"))
    get_settings.cache_clear()
    with get_engine().begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(BACKEND / "alembic.ini"), attributes={"configure_logger": False}), "head")
    yield
    get_engine().dispose()


@pytest.fixture(autouse=True)
def clean(database: None) -> None:
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE workspaces CASCADE"))
    get_redis().flushdb()


class Api(TestClient):
    """A signed-in browser-like client with a few shortcuts."""

    def ok(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self.request(method, f"/api/v1{path}", **kwargs)
        assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
        return response.json() if response.content else None

    def refused(self, status: int, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        response = self.request(method, f"/api/v1{path}", **kwargs)
        assert response.status_code == status, f"{method} {path}: {response.status_code} {response.text}"
        error: dict[str, Any] = response.json()["error"]
        assert error["message"]
        assert error["request_id"]
        return error

    def upload(self, data: pd.DataFrame | bytes, name: str = "data", *, dataset: str | None = None, **form: Any) -> Any:
        if isinstance(data, pd.DataFrame):
            buffer = io.BytesIO()
            data.to_csv(buffer, index=False)
            data = buffer.getvalue()
        path = f"/datasets/{dataset}/versions" if dataset else "/datasets"
        if not dataset:
            form["name"] = name
        return self.ok("POST", path, files={"file": (f"{name}.csv", data)}, data=form)


def client() -> Api:
    return Api(app, headers={"X-DataSentinel-Client": "tests"}, raise_server_exceptions=False)


@pytest.fixture
def signup() -> Callable[..., Api]:
    def create(email: str = "owner@example.com", workspace: str = "Lab") -> Api:
        api = client()
        api.ok(
            "POST",
            "/auth/register",
            json={"email": email, "name": "Test", "password": PASSWORD, "workspace": workspace},
        )
        return api

    return create


@pytest.fixture
def api(signup: Callable[..., Api]) -> Api:
    return signup()


@pytest.fixture
def work() -> Callable[[], int]:
    """Run every queued job with the real worker, child process included."""

    def run() -> int:
        worker, count = Worker(), 0
        while worker.run_once():
            count += 1
        return count

    return run


@pytest.fixture
def clean_frame() -> pd.DataFrame:
    return make_clean(800, np.random.default_rng(1))
