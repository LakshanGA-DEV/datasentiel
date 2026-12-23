"""Shared value types."""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict


class LogicalType(StrEnum):
    INTEGER = "integer"
    FLOAT = "float"
    BOOLEAN = "boolean"
    DATETIME = "datetime"
    STRING = "string"
    UNSUPPORTED = "unsupported"

    @property
    def is_numeric(self) -> bool:
        return self in (LogicalType.INTEGER, LogicalType.FLOAT)

    @property
    def is_categorical(self) -> bool:
        return self in (LogicalType.STRING, LogicalType.BOOLEAN)


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFORMATIONAL = "informational"

    @property
    def rank(self) -> int:
        return _SEVERITY_ORDER.index(self)


_SEVERITY_ORDER = [
    Severity.CRITICAL,
    Severity.HIGH,
    Severity.MEDIUM,
    Severity.LOW,
    Severity.INFORMATIONAL,
]


class Model(BaseModel):
    """Base for configs and results: unknown fields are an error, not a typo."""

    model_config = ConfigDict(extra="forbid")


def finite(value: Any) -> float | None:
    """Return a JSON-safe float, or ``None`` for NaN and infinities."""
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def scalar(value: Any) -> Any:
    """Convert numpy and pandas scalars to plain JSON-safe values."""
    if value is None:
        return None
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return finite(value)
    if isinstance(value, (bool, int, str)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def clip_text(value: Any, limit: int = 80) -> Any:
    """Shorten long strings kept as evidence so reports stay readable."""
    value = scalar(value)
    if isinstance(value, str) and len(value) > limit:
        return value[: limit - 1] + "…"
    return value
