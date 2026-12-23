"""Drift configuration.

The effect-size defaults are conventions, not scientific facts. 0.10 and 0.25
are the customary PSI cut-offs from credit-risk practice; the same numbers are
used for the normalised Wasserstein distance (in reference standard
deviations). Change them to fit the data.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator

from ..types import Model


class DriftConfig(Model):
    alpha: float = Field(default=0.05, gt=0, lt=0.5, description="False discovery rate across features.")
    min_samples: int = Field(default=50, ge=10, description="Fewer usable values than this is insufficient evidence.")
    bins: int = Field(default=10, ge=3, le=50, description="Reference-quantile bins for PSI and JSD.")

    psi_potential: float = Field(default=0.10, gt=0)
    psi_significant: float = Field(default=0.25, gt=0)
    wasserstein_potential: float = Field(default=0.10, gt=0)
    wasserstein_significant: float = Field(default=0.25, gt=0)

    missingness_potential: float = Field(default=0.05, gt=0, lt=1, description="Absolute change in missing share.")
    missingness_significant: float = Field(default=0.15, gt=0, lt=1)

    unseen_potential: float = Field(default=0.01, ge=0, lt=1, description="Share of rows with unseen categories.")

    discrete_max_unique: int = Field(
        default=10, ge=2, le=50, description="Numeric columns with this few distinct values are compared as categories."
    )
    max_categories: int = Field(default=100, ge=10, le=1000)
    identifier_ratio: float = Field(
        default=0.9, gt=0, le=1, description="Text columns with more distinct values than this share are not compared."
    )

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        for name in ("psi", "wasserstein", "missingness"):
            if getattr(self, f"{name}_potential") > getattr(self, f"{name}_significant"):
                raise ValueError(f"{name}_potential must not be larger than {name}_significant.")
        return self
