"""Seeded synthetic datasets with known faults.

``make_clean`` draws customer records from a fixed distribution. Each fault
function changes a copy and returns the ground truth of what it changed, so a
detector can be scored against facts instead of impressions.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

TARGET = "churned"
REGIONS = ["north", "south", "east", "west", "central"]
CHANNELS = ["web", "store", "partner", "phone", "referral"]
CLEAN_COLUMNS = [
    "customer_id", "age", "income", "tenure_months", "monthly_charges", "usage_gb",
    "support_calls", "region", "plan", "channel", "autopay", "signup_date", TARGET,
]  # fmt: skip


@dataclass(frozen=True)
class Fault:
    """One injected problem: what kind, where, and how strong."""

    kind: str
    column: str | None
    strength: float


@dataclass
class Sample:
    frame: pd.DataFrame
    faults: list[Fault] = field(default_factory=list)


def make_clean(rows: int, rng: np.random.Generator, first_id: int = 1) -> pd.DataFrame:
    age = np.clip(rng.normal(42, 13, rows), 18, 90).round().astype(int)
    income = np.exp(rng.normal(10.6, 0.45, rows)).round(2)
    tenure = rng.gamma(2.0, 14.0, rows).round().astype(int)
    premium = rng.random(rows) < 0.35
    charges = np.where(premium, rng.normal(89, 9, rows), rng.normal(42, 8, rows)).clip(5).round(2)
    usage = (rng.gamma(3.0, 6.0, rows) * np.where(premium, 1.6, 1.0)).round(3)
    calls = rng.poisson(1.1, rows)
    logit = -2.0 + 0.45 * calls - 0.02 * tenure + 0.008 * (charges - 55)
    churned = (rng.random(rows) < 1 / (1 + np.exp(-logit))).astype(int)
    start = np.datetime64("2023-01-01")
    return pd.DataFrame(
        {
            "customer_id": np.arange(first_id, first_id + rows),
            "age": age,
            "income": income,
            "tenure_months": tenure,
            "monthly_charges": charges,
            "usage_gb": usage,
            "support_calls": calls,
            "region": rng.choice(REGIONS, rows, p=[0.28, 0.22, 0.2, 0.18, 0.12]),
            "plan": np.where(premium, "premium", np.where(rng.random(rows) < 0.7, "standard", "basic")),
            "channel": rng.choice(CHANNELS, rows, p=[0.45, 0.25, 0.14, 0.1, 0.06]),
            "autopay": rng.random(rows) < 0.58,
            "signup_date": (start + rng.integers(0, 730, rows).astype("timedelta64[D]")).astype(str),
            TARGET: churned,
        }
    )


# ------------------------------------------------------------------ faults

NUMERIC = ["age", "income", "tenure_months", "monthly_charges", "usage_gb"]
CATEGORICAL = ["region", "plan", "channel"]


def missing_spike(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    column = str(rng.choice([*NUMERIC, *CATEGORICAL]))
    share = float(rng.uniform(0.08, 0.35))
    frame[column] = frame[column].astype(object)
    frame.loc[rng.random(len(frame)) < share, column] = None
    return [Fault("missing_spike", column, share)]


def duplicate_rows(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    share = float(rng.uniform(0.02, 0.15))
    count = int(share * len(frame))
    targets = rng.choice(len(frame), count, replace=False)
    sources = rng.choice(np.setdiff1d(np.arange(len(frame)), targets), count)
    frame.iloc[targets] = frame.iloc[sources].to_numpy()
    return [Fault("duplicate_rows", None, share)]


def numeric_shift(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Move a column by 0.35 to 1.0 of its standard deviations."""
    column = str(rng.choice(NUMERIC))
    strength = float(rng.uniform(0.35, 1.0))
    values = frame[column].astype(float)
    frame[column] = (values + strength * values.std()).round(2)
    return [Fault("numeric_shift", column, strength)]


def numeric_spread(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Widen a column around its mean by a factor of 1.5 to 2.2."""
    column = str(rng.choice(NUMERIC))
    strength = float(rng.uniform(1.5, 2.2))
    values = frame[column].astype(float)
    frame[column] = (values.mean() + strength * (values - values.mean())).round(2)
    return [Fault("numeric_spread", column, strength)]


def categorical_shift(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Recode 15% to 40% of the rows to one existing category."""
    column = str(rng.choice(CATEGORICAL))
    strength = float(rng.uniform(0.15, 0.4))
    winner = str(rng.choice(sorted(frame[column].dropna().unique())))
    frame.loc[rng.random(len(frame)) < strength, column] = winner
    return [Fault("categorical_shift", column, strength)]


def unseen_category(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    column = str(rng.choice(CATEGORICAL))
    strength = float(rng.uniform(0.02, 0.15))
    frame.loc[rng.random(len(frame)) < strength, column] = "unlisted"
    return [Fault("unseen_category", column, strength)]


def schema_change(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    column = str(rng.choice([*NUMERIC, *CATEGORICAL]))
    action = str(rng.choice(["remove", "add", "retype"]))
    if action == "remove":
        del frame[column]
    elif action == "add":
        column = "legacy_flag"
        frame[column] = rng.integers(0, 2, len(frame))
    else:
        column = str(rng.choice(NUMERIC))
        frame[column] = frame[column].map(lambda v: f"{v} units")
    return [Fault("schema_change", column, 1.0)]


def class_imbalance(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Lose 60% to 90% of the positive class by relabelling it."""
    strength = float(rng.uniform(0.6, 0.9))
    positive = frame[TARGET] == 1
    frame.loc[positive & (rng.random(len(frame)) < strength), TARGET] = 0
    return [Fault("class_imbalance", TARGET, strength)]


def invalid_values(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Write impossible values into 0.5% to 4% of the rows."""
    column, value = [("age", -1), ("income", -999.0), ("monthly_charges", 99_999.0), ("support_calls", -5)][
        int(rng.integers(0, 4))
    ]
    strength = float(rng.uniform(0.005, 0.04))
    frame.loc[rng.random(len(frame)) < strength, column] = value
    return [Fault("invalid_values", column, strength)]


def broken_relation(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Put the values of one column on the wrong rows, as a wrong sort or join does.

    Every column keeps its exact distribution. Only the relations to it are lost.
    """
    column = str(rng.choice(["plan", "monthly_charges", "usage_gb", "support_calls"]))
    frame[column] = rng.permutation(frame[column].to_numpy())
    return [Fault("broken_relation", column, 1.0)]


def leaked_label(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Add a column that is filled in after the outcome is known, wrong in up to 1% of the rows."""
    strength = float(rng.uniform(0.0, 0.01))
    known = np.where(rng.random(len(frame)) < strength, 1 - frame[TARGET], frame[TARGET])
    if rng.random() < 0.5:
        frame["account_state"] = np.where(known == 1, "closed", "open")
    else:
        frame["days_since_exit"] = np.where(known == 1, rng.integers(1, 90, len(frame)), 0)
    return [Fault("leaked_label", str(frame.columns[-1]), strength)]


FAULTS: dict[str, Callable[[pd.DataFrame, np.random.Generator], list[Fault]]] = {
    "missing_spike": missing_spike,
    "duplicate_rows": duplicate_rows,
    "numeric_shift": numeric_shift,
    "numeric_spread": numeric_spread,
    "categorical_shift": categorical_shift,
    "unseen_category": unseen_category,
    "schema_change": schema_change,
    "class_imbalance": class_imbalance,
    "invalid_values": invalid_values,
    "broken_relation": broken_relation,
    "leaked_label": leaked_label,
}


def multiple_faults(frame: pd.DataFrame, rng: np.random.Generator) -> list[Fault]:
    """Three different faults in three different columns."""
    faults: list[Fault] = []
    kinds = ["duplicate_rows", "missing_spike", "numeric_shift", "categorical_shift", "class_imbalance"]
    used: set[str | None] = set()
    for kind in rng.permutation(kinds):
        trial = frame.copy()
        added = FAULTS[str(kind)](trial, rng)
        if any(f.column in used for f in added):
            continue
        frame[trial.columns] = trial
        faults += added
        used |= {f.column for f in added}
        if len(faults) == 3:
            break
    return faults


def make_sample(kind: str, rows: int, seed: int) -> Sample:
    """``kind`` is "clean", "multiple" or a key of ``FAULTS``."""
    rng = np.random.default_rng([seed, rows, *kind.encode()])
    frame = make_clean(rows, rng, first_id=1_000_000)
    if kind == "clean":
        return Sample(frame)
    fault = multiple_faults if kind == "multiple" else FAULTS[kind]
    return Sample(frame, fault(frame, rng))
