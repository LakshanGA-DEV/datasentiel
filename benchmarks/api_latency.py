"""Response times of a running server, and the time from upload to decision.

    DATASENTINEL_API_KEY=... python -m benchmarks.api_latency http://localhost:8000

Needs a workspace with some analyses. Requests are sent one after another.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT)]

from datasentinel import DataSentinel

from benchmarks.environment import RESULTS
from benchmarks.generator import make_clean

REQUESTS = 60


def main(url: str) -> None:
    key = os.environ["DATASENTINEL_API_KEY"]
    client = DataSentinel(url, key)
    journeys = []
    with tempfile.TemporaryDirectory() as folder:
        for rows in (10_000, 200_000):
            name = f"latency-{rows}-{time.time_ns()}"
            for number in range(2):
                path = Path(folder) / f"{rows}-{number}.csv"
                make_clean(rows, np.random.default_rng([rows, number])).to_csv(path, index=False)
                started = time.perf_counter()
                dataset = client.datasets.upload(path, name)
                uploaded = time.perf_counter()
                reference = None if number == 0 else client.datasets.versions(dataset.id)[1].id
                decision = client.quality_gate(dataset.id, reference_version_id=reference)
                done = time.perf_counter()
            journeys.append({"rows": rows, "upload_seconds": round(uploaded - started, 2),
                             "decision_seconds": round(done - uploaded, 2), "status": decision.status})  # fmt: skip
            analysis = decision.analysis_id
            version = client.datasets.versions(dataset.id)[0].id

    table = []
    with httpx.Client(base_url=url, headers={"Authorization": f"Bearer {key}"}) as http:
        for label, path in (
            ("Command center", "/api/v1/overview"),
            ("Dataset list", "/api/v1/datasets"),
            ("Dataset", f"/api/v1/datasets/{dataset.id}"),
            ("Profile", f"/api/v1/dataset-versions/{version}/profile"),
            ("Full analysis result", f"/api/v1/analyses/{analysis}"),
            ("HTML report", f"/api/v1/analyses/{analysis}/report"),
        ):
            times, size = [], 0
            for _ in range(REQUESTS):
                started = time.perf_counter()
                response = http.get(path)
                times.append((time.perf_counter() - started) * 1000)
                response.raise_for_status()
                size = len(response.content)
            table.append({"endpoint": label, "p50_ms": round(float(np.percentile(times, 50)), 1),
                          "p95_ms": round(float(np.percentile(times, 95)), 1), "kb": round(size / 1024, 1)})  # fmt: skip
    result = {"requests_per_endpoint": REQUESTS, "journeys": journeys, "endpoints": table}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "api_latency.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000")
