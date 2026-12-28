"""Write the sample datasets that ship with DataSentinel.

    python scripts/make_sample_data.py

The records are synthetic. The files are committed so that the application can
be tried at once; running this again reproduces them byte for byte.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from benchmarks.generator import make_clean  # noqa: E402

OUT = ROOT / "sample_data"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(2026)
    make_clean(6_000, rng, first_id=1).to_csv(OUT / "customers_v1_reference.csv", index=False)

    make_clean(5_500, rng, first_id=6_001).to_csv(OUT / "customers_v2_healthy.csv", index=False)

    drifted = make_clean(5_800, rng, first_id=11_501)
    drifted["income"] = (drifted["income"] * 1.32).round(2)
    drifted.loc[rng.random(len(drifted)) < 0.22, "channel"] = "marketplace"
    drifted.loc[rng.random(len(drifted)) < 0.11, "usage_gb"] = np.nan
    drifted.to_csv(OUT / "customers_v3_drifted.csv", index=False)

    broken = make_clean(5_200, rng, first_id=17_301)
    broken["age"] = broken["age"].astype(object)
    broken.loc[rng.random(len(broken)) < 0.02, "age"] = -1
    broken.loc[rng.random(len(broken)) < 0.006, "age"] = "unknown"
    broken.loc[rng.random(len(broken)) < 0.03, "monthly_charges"] = 99_999.0
    broken.loc[rng.random(len(broken)) < 0.28, "income"] = np.nan
    broken.loc[rng.random(len(broken)) < 0.05, "region"] = "North "
    broken.iloc[-260:] = broken.iloc[:260].to_numpy()
    path = OUT / "customers_v4_broken.csv"
    broken.to_csv(path, index=False)
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("22999,41,52000.10\n" * 9)  # Rows with missing fields.

    # Every column looks right on its own. Two of them sit on the wrong rows, as
    # after a join without a key, and a new column tells who has already left.
    rng = np.random.default_rng(505)
    misaligned = make_clean(5_400, rng, first_id=23_001)
    order = rng.permutation(len(misaligned))
    misaligned[["monthly_charges", "usage_gb"]] = misaligned[["monthly_charges", "usage_gb"]].to_numpy()[order]
    misaligned["account_state"] = np.where(misaligned["churned"] == 1, "closed", "open")
    misaligned.to_csv(OUT / "customers_v5_misaligned.csv", index=False)

    rng = np.random.default_rng(77)
    rows = 4_000
    price = np.exp(rng.normal(3.1, 0.7, rows)).round(2)
    quantity = rng.integers(1, 9, rows)
    import pandas as pd

    orders = pd.DataFrame(
        {
            "order_id": np.arange(50_000, 50_000 + rows),
            "ordered_at": pd.Timestamp("2026-11-01", tz="UTC") + pd.to_timedelta(rng.integers(0, 40 * 86_400, rows), unit="s"),
            "sku": rng.choice([f"SKU-{i:04d}" for i in range(180)], rows),
            "unit_price": price,
            "quantity": quantity,
            "total": (price * quantity).round(2),
            "payment": rng.choice(["card", "upi", "netbanking", "cash"], rows, p=[0.4, 0.42, 0.1, 0.08]),
            "delivery_days": rng.poisson(3.2, rows),
        }
    )
    orders.to_parquet(OUT / "orders_v1.parquet", index=False)
    for file in sorted(OUT.iterdir()):
        print(f"{file.name}: {file.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
