"""Type inference over every value of a text column.

The rule: a column gets a non-text type when at least ``threshold`` of its
non-missing values parse as that type. The values that do not parse are
counted and kept, so a few bad tokens are reported instead of silently turning
the whole column into text (or silently becoming nulls).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from ..types import LogicalType

#: Text treated as a missing value, after trimming spaces.
NULL_TOKENS = ["", "NA", "N/A", "n/a", "#N/A", "NULL", "null", "Null", "None", "NaN", "nan", "NaT"]

_INTEGER = r"^[+-]?[0-9]{1,18}$"
_NUMBER = r"^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]{1,3})?$"
_INFINITY = r"^[+-]?(?i:inf|infinity)$"
#: 007 or 02139: digits that would lose information as a number.
_CODE = r"^[+-]?0[0-9]+$"
_LONG_DIGITS = r"^[+-]?[0-9]{19,}$"
_ISO_DATETIME = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"([T ][0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?$"
)


def _matches(array: pa.ChunkedArray, pattern: str) -> pa.ChunkedArray:
    # Arrow uses RE2, which runs in linear time whatever the input.
    return pc.match_substring_regex(array, pattern)


def _count(mask: pa.ChunkedArray) -> int:
    return int(pc.sum(mask).as_py() or 0)


def normalise_nulls(array: pa.ChunkedArray) -> pa.ChunkedArray:
    """Replace null tokens with real nulls. Other values are left untouched."""
    trimmed = pc.utf8_trim_whitespace(array)
    is_token = pc.is_in(trimmed, value_set=pa.array(NULL_TOKENS))
    return pc.if_else(is_token, pa.scalar(None, pa.string()), array)


def parse_numbers(array: pa.ChunkedArray) -> np.ndarray:
    """Text to float64; NaN where the text is missing or not a number."""
    trimmed = pc.utf8_trim_whitespace(array)
    ok = pc.or_(_matches(trimmed, _NUMBER), _matches(trimmed, _INFINITY))
    cleaned = pc.if_else(ok, trimmed, pa.scalar(None, pa.string()))
    # Arrow's float parser rejects a leading "+".
    cleaned = pc.replace_substring_regex(cleaned, r"^\+", "")
    return cleaned.cast(pa.float64()).to_numpy()


def parse_datetimes(array: pa.ChunkedArray) -> pd.Series:
    """ISO 8601 text to UTC timestamps; NaT where it does not parse."""
    trimmed = pc.utf8_trim_whitespace(array)
    cleaned = pc.if_else(_matches(trimmed, _ISO_DATETIME), trimmed, pa.scalar(None, pa.string()))
    return pd.Series(
        pd.to_datetime(pd.Series(cleaned.to_pylist(), dtype="object"), format="ISO8601", errors="coerce", utc=True)
    )


def infer_type(array: pa.ChunkedArray, threshold: float = 0.95) -> tuple[LogicalType, int]:
    """Return the logical type and how many non-null values do not fit it."""
    present = len(array) - array.null_count
    if present == 0:
        return LogicalType.STRING, 0
    trimmed = pc.utf8_trim_whitespace(array)

    lowered = pc.utf8_lower(trimmed)
    if _count(pc.is_in(lowered, value_set=pa.array(["true", "false"]))) == present:
        return LogicalType.BOOLEAN, 0

    needed = threshold * present
    if _count(_matches(trimmed, _CODE)) or _count(_matches(trimmed, _LONG_DIGITS)):
        return LogicalType.STRING, 0

    integers = _count(_matches(trimmed, _INTEGER))
    numbers = _count(_matches(trimmed, _NUMBER)) + _count(_matches(trimmed, _INFINITY))
    if numbers >= needed:
        kind = LogicalType.INTEGER if integers == numbers else LogicalType.FLOAT
        return kind, present - numbers

    if _count(_matches(trimmed, _ISO_DATETIME)) >= needed:
        parsed = int(parse_datetimes(array).notna().sum())
        if parsed >= needed:
            return LogicalType.DATETIME, present - parsed

    return LogicalType.STRING, 0


def numeric_share(array: pa.ChunkedArray) -> float:
    """Share of non-null text values that read as numbers."""
    present = len(array) - array.null_count
    if present == 0:
        return 0.0
    return _count(_matches(pc.utf8_trim_whitespace(array), _NUMBER)) / present


def convert(array: pa.ChunkedArray, kind: LogicalType) -> pa.ChunkedArray:
    """Convert clean text (no invalid tokens) to its physical type."""
    trimmed = pc.utf8_trim_whitespace(array)
    if kind is LogicalType.INTEGER:
        return pc.replace_substring_regex(trimmed, r"^\+", "").cast(pa.int64())
    if kind is LogicalType.FLOAT:
        return pa.chunked_array([pa.array(parse_numbers(array), from_pandas=True, type=pa.float64())])
    if kind is LogicalType.BOOLEAN:
        return pc.if_else(pc.is_null(trimmed), pa.scalar(None, pa.bool_()), pc.equal(pc.utf8_lower(trimmed), "true"))
    if kind is LogicalType.DATETIME:
        parsed = parse_datetimes(array)
        return pa.chunked_array([pa.array(parsed, type=pa.timestamp("us", tz="UTC"), from_pandas=True)])
    return array


PHYSICAL_TYPES: dict[LogicalType, pa.DataType] = {
    LogicalType.INTEGER: pa.int64(),
    LogicalType.FLOAT: pa.float64(),
    LogicalType.BOOLEAN: pa.bool_(),
    LogicalType.DATETIME: pa.timestamp("us", tz="UTC"),
    LogicalType.STRING: pa.string(),
}
