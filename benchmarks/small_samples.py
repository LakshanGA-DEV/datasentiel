"""How often do small clean datasets raise an alarm?

    python -m benchmarks.small_samples
"""

from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor

from benchmarks.config import FIRST_SEED
from benchmarks.detection import _evaluate
from benchmarks.environment import RESULTS

SIZES, SEEDS = (100, 200, 300, 500), 200


def main() -> None:
    out = []
    for rows in SIZES:
        with ProcessPoolExecutor() as pool:
            jobs = [("clean", rows, FIRST_SEED + i, None) for i in range(SEEDS)]
            results = list(pool.map(_evaluate, jobs, chunksize=5))
        drift = sum(any(d["detector"] == "datasentinel" and d["fault"] == "distribution" and d["flagged"] for d in ds) for _, ds in results)
        out.append({"rows": rows, "datasets": SEEDS, "drift_alarms": drift,
                    "not_passed": sum(sample["status"] != "PASS" for sample, _ in results)})  # fmt: skip
        print(out[-1])
    (RESULTS / "small_samples.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
