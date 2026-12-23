"""Train a model only when the data passes the quality gate.

    export DATASENTINEL_URL=http://localhost:3000
    export DATASENTINEL_API_KEY=...
    python examples/python/train_with_gate.py sample_data/customers_v2_healthy.csv
"""

from __future__ import annotations

import sys

from datasentinel import DataSentinel


def main(path: str) -> int:
    client = DataSentinel()
    dataset = client.datasets.upload(path, "customers_training", target_column="churned")
    decision = client.quality_gate(dataset.id)
    print(f"{decision.status}: {decision.summary} (score {decision.quality_score})")
    if not decision.ok:
        for finding in decision.blocking:
            print(f"  [{finding.severity}] {finding.message}")
        return 1
    print("The data may be used. Start the training here.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
