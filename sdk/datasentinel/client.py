"""Client for the DataSentinel REST API.

from datasentinel import DataSentinel

client = DataSentinel(api_url="http://localhost:8000", api_key="dsk_...")
dataset = client.datasets.upload("train.csv")
decision = client.quality_gate(dataset.id)
print(decision.status)
"""

from __future__ import annotations

import builtins
import os
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any
from urllib.parse import quote

import httpx

from ._version import __version__
from .errors import AnalysisFailed, ApiError, ConnectionFailed, DataSentinelError, WaitTimeout
from .models import Analysis, CleaningPlan, Contract, Dataset, Decision, Policy, Profile, Version

# Named here because the resources below have a method called ``list``.
_Rules = list[dict[str, Any]]
_Versions = list[Version]

_RETRIED = {429, 502, 503, 504}


class DataSentinel:
    """Entry point. Can be used as a context manager.

    ``api_url`` and ``api_key`` fall back to the ``DATASENTINEL_URL`` and
    ``DATASENTINEL_API_KEY`` environment variables.
    """

    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        *,
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        url = api_url or os.environ.get("DATASENTINEL_URL") or "http://localhost:8000"
        key = api_key or os.environ.get("DATASENTINEL_API_KEY")
        if not key:
            raise DataSentinelError("No API key. Pass api_key or set DATASENTINEL_API_KEY.")
        self._http = httpx.Client(
            base_url=url.rstrip("/") + "/api/v1",
            headers={"Authorization": f"Bearer {key}", "User-Agent": f"datasentinel-python/{__version__}"},
            timeout=httpx.Timeout(timeout, read=max(timeout, 300.0)),
            transport=transport,
        )
        self.datasets = Datasets(self)
        self.contracts = Contracts(self)
        self.policies = Policies(self)
        self.analyses = Analyses(self)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> DataSentinel:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    def request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send a request and return the decoded body. Safe reads are retried."""
        attempts = 4 if method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as error:
                if attempt == attempts:
                    raise ConnectionFailed(f"Cannot reach {self._http.base_url.host}: {error}") from error
                time.sleep(0.5 * 2**attempt)
                continue
            if response.status_code in _RETRIED and attempt < attempts:
                wait = response.headers.get("retry-after", "")
                time.sleep(min(60.0, float(wait)) if wait.isdigit() else 0.5 * 2**attempt)
                continue
            if response.is_success:
                if not response.content:
                    return None
                is_json = response.headers.get("content-type", "").startswith("application/json")
                return response.json() if is_json else response.text
            raise _error(response)
        raise AssertionError("unreachable")

    # ---- workflow shortcuts

    def profile(self, dataset_id: str, *, version_id: str | None = None, timeout: float = 600.0) -> Profile:
        """The profile of a dataset's latest version, waiting until it is ready."""
        return self._wait_for_profile(version_id or self._latest_version(dataset_id), timeout)

    def _wait_for_profile(self, target: str, timeout: float = 600.0) -> Profile:
        deadline = time.monotonic() + timeout
        delay = 0.3
        while True:
            try:
                return Profile.from_api(self.request("GET", f"/dataset-versions/{target}/profile"))
            except ApiError as error:
                if error.code != "not_ready":
                    raise
            # Profiling may have failed; do not wait for something that will not come.
            runs = self.request(
                "GET", "/analyses", params={"kind": "profile", "dataset_id": self._dataset_of(target), "limit": 50}
            )
            mine = [a for a in runs["items"] if a["dataset"]["version_id"] == target]
            if mine and mine[0]["status"] in ("failed", "cancelled"):
                raise AnalysisFailed(mine[0]["id"], mine[0]["status"], mine[0]["error_message"])
            if time.monotonic() > deadline:
                raise WaitTimeout(f"The profile was not ready after {timeout:g} seconds.")
            time.sleep(delay)
            delay = min(delay * 1.5, 5.0)

    def _latest_version(self, dataset_id: str) -> str:
        latest = self.datasets.get(dataset_id).latest_version
        if latest is None:
            raise DataSentinelError("The dataset has no versions.")
        return latest.id

    def _dataset_of(self, version_id: str) -> str:
        return str(self.request("GET", f"/dataset-versions/{version_id}")["dataset_id"])

    def validate(
        self, dataset_id: str, contract: str | None = None, *, version_id: str | None = None, timeout: float = 1800.0
    ) -> Analysis:
        """Check a contract. Without one, the dataset's own contract is used."""
        return self.analyses.run(
            dataset_id, kind="validation", contract=contract, version_id=version_id, timeout=timeout
        )

    def compare(
        self,
        dataset_id: str,
        reference_version_id: str | None = None,
        *,
        version_id: str | None = None,
        config: dict[str, Any] | None = None,
        timeout: float = 1800.0,
    ) -> Analysis:
        """Check for drift. Without a reference, the dataset's baseline is used."""
        return self.analyses.run(
            dataset_id, kind="drift", reference_version_id=reference_version_id, version_id=version_id,
            config=config, timeout=timeout,
        )  # fmt: skip

    def quality_gate(
        self,
        dataset_id: str,
        *,
        contract: str | None = None,
        policy: str | None = None,
        reference_version_id: str | None = None,
        version_id: str | None = None,
        config: dict[str, Any] | None = None,
        timeout: float = 1800.0,
    ) -> Decision:
        """Run a full analysis and return the release decision."""
        analysis = self.analyses.run(
            dataset_id, kind="full", contract=contract, policy=policy, reference_version_id=reference_version_id,
            version_id=version_id, config=config, timeout=timeout,
        )  # fmt: skip
        return self.analyses.decision(analysis.id)


def _error(response: httpx.Response) -> ApiError:
    try:
        body = response.json()["error"]
        return ApiError(
            response.status_code, body["code"], body["message"], body.get("request_id"), body.get("details")
        )
    except (ValueError, KeyError, TypeError):
        return ApiError(response.status_code, "http_error", f"The server answered with HTTP {response.status_code}.")


class _Resource:
    def __init__(self, client: DataSentinel) -> None:
        self._client = client

    def _pages(self, path: str, **params: Any) -> Iterator[dict[str, Any]]:
        params = {k: v for k, v in params.items() if v is not None}
        offset = 0
        while True:
            page = self._client.request("GET", path, params={**params, "limit": 100, "offset": offset})
            yield from page["items"]
            offset += len(page["items"])
            if not page["items"] or offset >= page["total"]:
                return


class Datasets(_Resource):
    def upload(
        self,
        path: str | Path,
        name: str | None = None,
        *,
        dataset_id: str | None = None,
        new_version: bool = True,
        description: str = "",
        project: str = "default",
        target_column: str | None = None,
        source: str = "",
        note: str = "",
        encoding: str = "utf-8",
        delimiter: str | None = None,
        text_columns: Sequence[str] = (),
    ) -> Dataset:
        """Upload a CSV or Parquet file.

        ``name`` defaults to the file name. When a dataset with that name
        exists, the file becomes its next version; pass ``new_version=False``
        to get an error instead. ``text_columns`` of a CSV file are kept
        exactly as written: ``None``, ``007`` or ``1.0`` stay text.
        """
        path = Path(path)
        if not path.is_file():
            raise DataSentinelError(f"There is no file at {path}.")
        name = name or path.stem
        if dataset_id is None and new_version:
            try:
                dataset_id = self.get(name).id
            except ApiError as error:
                if error.status != 404:
                    raise
        form: dict[str, Any] = {"source": source, "note": note, "encoding": encoding}
        if delimiter:
            form["delimiter"] = "tab" if delimiter == "\t" else delimiter
        if text_columns:
            form["text_columns"] = list(text_columns)
        if dataset_id is None:
            form |= {"name": name, "description": description, "project": project}
            if target_column:
                form["target_column"] = target_column
        endpoint = f"/datasets/{dataset_id}/versions" if dataset_id else "/datasets"
        with path.open("rb") as handle:
            body = self._client.request("POST", endpoint, files={"file": (path.name, handle)}, data=form)
        return Dataset.from_api(body["dataset"], body)

    def get(self, dataset: str) -> Dataset:
        """``dataset`` is an id or a name."""
        return Dataset.from_api(self._client.request("GET", f"/datasets/{_quote(dataset)}"))

    def list(
        self, *, search: str | None = None, project: str | None = None, status: str | None = None
    ) -> list[Dataset]:
        return [Dataset.from_api(d) for d in self._pages("/datasets", search=search, project=project, status=status)]

    def versions(self, dataset: str) -> _Versions:
        """Newest first."""
        return [Version.from_api(v) for v in self._pages(f"/datasets/{self.get(dataset).id}/versions")]

    def update(self, dataset: str, **settings: Any) -> Dataset:
        """Change release settings: ``contract_id``, ``policy_id``, ``baseline_version_id``, ``target_column``..."""
        return Dataset.from_api(self._client.request("PATCH", f"/datasets/{self.get(dataset).id}", json=settings))

    def archive(self, dataset: str) -> None:
        self._client.request("DELETE", f"/datasets/{self.get(dataset).id}")

    def restore(self, dataset_id: str) -> Dataset:
        """Bring an archived dataset back. Archived datasets are found by id only."""
        return Dataset.from_api(self._client.request("POST", f"/datasets/{_quote(dataset_id)}/restore"))

    def erase(self, dataset: str, *, confirm: str) -> dict[str, Any]:
        """Delete a dataset with its files, versions and analyses for good. Needs an owner's key.

        ``confirm`` must repeat the dataset's name. Returns what was removed.
        """
        removed: dict[str, Any] = self._client.request(
            "POST", f"/datasets/{self.get(dataset).id}/erasure", json={"confirm": confirm}
        )
        return removed

    def history(self, dataset: str, column: str | None = None) -> dict[str, Any]:
        """Size, quality and drift of each version, oldest first; with ``column`` also that column's values."""
        params = {"column": column} if column else {}
        path = f"/datasets/{self.get(dataset).id}/history"
        found: dict[str, Any] = self._client.request("GET", path, params=params)
        return found

    def cleaning_plan(self, dataset: str, *, version_id: str | None = None) -> CleaningPlan:
        """Repairs for the problems in the profile, as a pandas script to read and run yourself."""
        version = version_id or self._client._latest_version(dataset)
        self._client._wait_for_profile(version)
        return CleaningPlan.from_api(self._client.request("GET", f"/dataset-versions/{version}/cleaning"))


class Contracts(_Resource):
    def get(self, contract: str) -> Contract:
        """``contract`` is an id or a name."""
        return Contract.from_api(self._client.request("GET", f"/contracts/{_quote(contract)}"))

    def list(self) -> list[Contract]:
        return [Contract.from_api(c) for c in self._pages("/contracts")]

    def save(self, name: str, rules: _Rules, *, description: str = "", note: str = "") -> Contract:
        """Create the contract, or add a version when its rules changed."""
        body = {"rules": rules}
        try:
            existing = self.get(name)
        except ApiError as error:
            if error.status != 404:
                raise
            payload = {"name": name, "description": description, "body": body, "note": note}
            return Contract.from_api(self._client.request("POST", "/contracts", json=payload))
        try:
            return Contract.from_api(
                self._client.request("POST", f"/contracts/{existing.id}/versions", json={"body": body, "note": note})
            )
        except ApiError as error:
            if error.code == "conflict" and "Nothing changed" in error.message:
                return existing
            raise

    def add_rule(self, contract: str, rule: dict[str, Any], *, note: str = "") -> Contract:
        """Add one rule, or replace the rule with the same id, as a new version."""
        path = f"/contracts/{self.get(contract).id}/rules"
        return Contract.from_api(self._client.request("POST", path, json={"rule": rule, "note": note}))

    def draft(self, version_id: str, name: str) -> Contract:
        """Describe an uploaded version as a contract. Review it before use."""
        self._client._wait_for_profile(version_id)
        return Contract.from_api(
            self._client.request("POST", f"/dataset-versions/{version_id}/contract-draft", params={"name": name})
        )


class Policies(_Resource):
    def get(self, policy: str) -> Policy:
        """``policy`` is an id or a name."""
        return Policy.from_api(self._client.request("GET", f"/policies/{_quote(policy)}"))

    def list(self) -> list[Policy]:
        return [Policy.from_api(p) for p in self._pages("/policies")]


class Analyses(_Resource):
    def start(
        self,
        dataset: str,
        *,
        kind: str = "full",
        contract: str | None = None,
        policy: str | None = None,
        version_id: str | None = None,
        reference_version_id: str | None = None,
        config: dict[str, Any] | None = None,
    ) -> Analysis:
        """Queue an analysis and return without waiting."""
        body = {
            "kind": kind, "dataset": dataset, "contract": contract, "policy": policy, "dataset_version_id": version_id,
            "reference_version_id": reference_version_id, "config": config,
        }  # fmt: skip
        body = {k: v for k, v in body.items() if v is not None}
        return Analysis.from_api(self._client.request("POST", "/analyses", json=body))

    def wait(self, analysis_id: str, *, timeout: float = 1800.0) -> Analysis:
        """Wait for the end and return the full result. Raises if it failed."""
        deadline = time.monotonic() + timeout
        delay = 0.3
        while True:
            state = self._client.request("GET", f"/analyses/{analysis_id}/status")
            if state["status"] == "completed":
                return self.get(analysis_id)
            if state["status"] in ("failed", "cancelled"):
                raise AnalysisFailed(analysis_id, state["status"], state["error_message"])
            if time.monotonic() > deadline:
                raise WaitTimeout(f"Analysis {analysis_id} is still {state['status']} after {timeout:g} seconds.")
            time.sleep(delay)
            delay = min(delay * 1.5, 5.0)

    def run(self, dataset: str, *, timeout: float = 1800.0, **options: Any) -> Analysis:
        return self.wait(self.start(dataset, **options).id, timeout=timeout)

    def get(self, analysis_id: str) -> Analysis:
        return Analysis.from_api(self._client.request("GET", f"/analyses/{_quote(analysis_id)}"))

    def list(self, *, dataset_id: str | None = None, decision: str | None = None) -> list[Analysis]:
        return [Analysis.from_api(a) for a in self._pages("/analyses", dataset_id=dataset_id, decision=decision)]

    def decision(self, analysis_id: str) -> Decision:
        return Decision.from_api(self._client.request("GET", f"/analyses/{_quote(analysis_id)}/decision"))

    def rows(self, analysis_id: str, rule_id: str) -> builtins.list[int]:
        """Every row number (1 = first data row) that breaks a contract rule. A result lists only the first few."""
        path = f"/analyses/{_quote(analysis_id)}/rules/{_quote(rule_id)}/rows"
        found: builtins.list[int] = []
        while True:
            page = self._client.request("GET", path, params={"limit": 10_000, "offset": len(found)})
            found += page["rows"]
            if not page["rows"] or len(found) >= page["total"]:
                return found

    def report(self, analysis_id: str, format: str = "markdown") -> str:
        """The report as ``markdown``, ``html`` or ``json`` text."""
        path = f"/analyses/{_quote(analysis_id)}/report"
        response = self._client._http.get(path, params={"format": format})
        if not response.is_success:
            raise _error(response)
        return response.text


def _quote(text: str) -> str:
    return quote(str(text), safe="")
