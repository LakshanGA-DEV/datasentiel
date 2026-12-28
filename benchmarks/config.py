"""What the published benchmarks run. The values are copied into the results."""

from __future__ import annotations

from dataclasses import dataclass

#: Evaluation seeds start here. Tests and development used other seeds. A first
#: evaluation on seeds from 910,000 led to two corrections of the drift rule for
#: small samples, so those seeds were retired. Release 1.0 was measured on seeds
#: from 930,000. The thresholds of release 1.1 were chosen on seeds below 10,000,
#: and both releases were then measured on the seeds below, which nobody had used.
FIRST_SEED = 950_000

#: Columns every detector judges. Identifiers and dates are left out for all.
NUMERIC = ("age", "income", "tenure_months", "monthly_charges", "usage_gb", "support_calls")
CATEGORICAL = ("region", "plan", "channel", "autopay", "churned")


@dataclass(frozen=True)
class Detection:
    rows: tuple[int, ...] = (1_000, 10_000)
    seeds: int = 100
    clean_seeds: int = 300
    #: Mean shift of `income` in reference standard deviations, for the sensitivity curve.
    shifts: tuple[float, ...] = (0.0, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5)
    shift_seeds: int = 100


@dataclass(frozen=True)
class Performance:
    #: name -> rows; 13 columns each.
    sizes: tuple[tuple[str, int], ...] = (
        ("small", 10_000), ("", 50_000), ("medium", 200_000), ("", 600_000), ("large", 2_000_000),
    )  # fmt: skip
    #: Column counts tried at 100,000 rows.
    widths: tuple[int, ...] = (13, 52, 104)
    repeats: int = 3


QUICK_DETECTION = Detection(rows=(1_000,), seeds=4, clean_seeds=8, shifts=(0.0, 0.5), shift_seeds=4)
QUICK_PERFORMANCE = Performance(sizes=(("small", 10_000), ("medium", 50_000)), widths=(13, 26), repeats=1)
