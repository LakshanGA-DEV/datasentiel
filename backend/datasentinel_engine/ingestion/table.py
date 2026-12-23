"""Columnar access to an ingested dataset.

``Table`` reads one column at a time from the stored Parquet copy, so memory
grows with the number of rows and not with rows x columns.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ..errors import AnalysisError
from ..types import LogicalType, Model
from .inference import parse_datetimes, parse_numbers


class ColumnSchema(Model):
    """What ingestion learned about one column."""

    name: str
    logical_type: LogicalType
    physical_type: str
    nullable: bool
    #: Non-null values that could not be read as ``logical_type``.
    invalid_count: int = 0
    #: True when the column holds no value at all, so its type is unknown.
    all_missing: bool = False
    #: Name in the uploaded file, when it had to be changed.
    original_name: str | None = None


@dataclass
class ColumnData:
    """One column in memory.

    ``missing`` marks absent values. ``invalid`` marks values that are present
    but do not parse as the column's type; they are never counted as missing.
    """

    schema: ColumnSchema
    arrow: pa.ChunkedArray
    missing: np.ndarray
    invalid: np.ndarray

    @property
    def name(self) -> str:
        return self.schema.name

    @property
    def logical_type(self) -> LogicalType:
        return self.schema.logical_type

    def __len__(self) -> int:
        return len(self.missing)

    @property
    def usable(self) -> np.ndarray:
        return ~(self.missing | self.invalid)

    @cached_property
    def numeric(self) -> np.ndarray:
        """float64 values; NaN where missing or invalid. Infinities are kept."""
        if not self.logical_type.is_numeric:
            raise AnalysisError(f"Column '{self.name}' is not numeric.")
        if pa.types.is_string(self.arrow.type) or pa.types.is_large_string(self.arrow.type):
            return parse_numbers(self.arrow)
        return self.arrow.cast(pa.float64(), safe=False).to_numpy()

    @cached_property
    def datetimes(self) -> pd.Series:
        if self.logical_type is not LogicalType.DATETIME:
            raise AnalysisError(f"Column '{self.name}' is not a datetime column.")
        if pa.types.is_string(self.arrow.type) or pa.types.is_large_string(self.arrow.type):
            return parse_datetimes(self.arrow)
        return pd.Series(pd.to_datetime(self.arrow.to_pandas(), utc=True))

    @cached_property
    def text(self) -> pa.ChunkedArray:
        """Values as strings (null where missing)."""
        if pa.types.is_string(self.arrow.type):
            return self.arrow
        return self.arrow.cast(pa.string())

    @cached_property
    def value_counts(self) -> pd.Series:
        """Count per distinct non-missing value, as text, most frequent first."""
        counts = pc.value_counts(pc.drop_null(self.text))
        pairs = zip(counts.field("counts").to_pylist(), counts.field("values").to_pylist(), strict=True)
        # Sort by count, then by value, so that ties are reproducible.
        ordered = sorted(pairs, key=lambda pair: (-pair[0], pair[1]))
        return pd.Series([c for c, _ in ordered], index=[v for _, v in ordered], dtype="int64")

    def distinct_count(self) -> int:
        return int(pc.count_distinct(self.arrow, mode="only_valid").as_py())


class Table:
    """A stored dataset: a Parquet file plus the schema found at ingestion."""

    def __init__(self, path: Path, columns: list[ColumnSchema]) -> None:
        self.path = Path(path)
        self.columns = columns
        self._by_name = {column.name: column for column in columns}
        self._file = pq.ParquetFile(self.path)

    @property
    def num_rows(self) -> int:
        return int(self._file.metadata.num_rows)

    @property
    def column_names(self) -> list[str]:
        return [column.name for column in self.columns]

    def has(self, name: str) -> bool:
        return name in self._by_name

    def schema_of(self, name: str) -> ColumnSchema:
        return self._by_name[name]

    def load(self, name: str) -> ColumnData:
        schema = self._by_name[name]
        array = self._file.read(columns=[name]).column(0)
        if pa.types.is_floating(array.type):
            # NaN is how floating-point files spell "missing".
            array = pc.if_else(pc.is_nan(array), pa.scalar(None, array.type), array)
        missing = pc.is_null(array).to_numpy()
        invalid = np.zeros(len(missing), dtype=bool)
        if schema.invalid_count:
            if schema.logical_type.is_numeric:
                invalid = np.isnan(parse_numbers(array)) & ~missing
            elif schema.logical_type is LogicalType.DATETIME:
                invalid = parse_datetimes(array).isna().to_numpy() & ~missing
        return ColumnData(schema=schema, arrow=array, missing=missing, invalid=invalid)

    def iter_columns(self) -> Iterator[ColumnData]:
        for name in self.column_names:
            yield self.load(name)

    def head(self, limit: int = 50, offset: int = 0) -> list[dict[str, object]]:
        """A page of rows for previews, read without loading the whole file."""
        rows: list[dict[str, object]] = []
        position = 0
        for batch in self._file.iter_batches(batch_size=4096):
            end = position + batch.num_rows
            if end > offset:
                start = max(0, offset - position)
                rows.extend(batch.slice(start, limit - len(rows)).to_pylist())
                if len(rows) >= limit:
                    break
            position = end
        return rows

    def row_hashes(self, subset: list[str] | None = None) -> np.ndarray:
        """A 64-bit hash per row, used to count duplicates.

        Equal rows always collide. For 10 million distinct rows, the chance of
        any false collision is about 3 in a million.
        """
        names = subset or self.column_names
        result = np.zeros(self.num_rows, dtype=np.uint64)
        for position, name in enumerate(names):
            array = self._file.read(columns=[name]).column(0)
            result = _mix(result ^ (_hash_column(array) + np.uint64(position + 1)))
        return result


_MULTIPLIER_1 = np.uint64(0xBF58476D1CE4E5B9)
_MULTIPLIER_2 = np.uint64(0x94D049BB133111EB)
_NULL_HASH = np.uint64(0x9E3779B97F4A7C15)


def _mix(values: np.ndarray) -> np.ndarray:
    """SplitMix64 finaliser."""
    values = (values ^ (values >> np.uint64(30))) * _MULTIPLIER_1
    values = (values ^ (values >> np.uint64(27))) * _MULTIPLIER_2
    return values ^ (values >> np.uint64(31))


def _hash_column(array: pa.ChunkedArray) -> np.ndarray:
    encoded = array.combine_chunks().dictionary_encode()
    if isinstance(encoded, pa.ChunkedArray):
        encoded = encoded.combine_chunks()
    values = encoded.dictionary
    if pa.types.is_floating(values.type):
        # Adding 0.0 turns -0.0 into 0.0, so the two compare equal.
        bits = (values.to_numpy(zero_copy_only=False).astype(np.float64) + 0.0).view(np.uint64)
        hashed = _mix(bits)
    else:
        text = values.cast(pa.string()).to_numpy(zero_copy_only=False)
        hashed = pd.util.hash_array(text.astype(object), categorize=False)
    hashed = np.append(hashed, _NULL_HASH)
    codes = encoded.indices.fill_null(len(hashed) - 1).to_numpy(zero_copy_only=False)
    result: np.ndarray = hashed[codes]
    if pa.types.is_floating(values.type):
        nan = np.isnan(values.to_numpy(zero_copy_only=False).astype(np.float64))
        if nan.any():
            result = np.where(np.append(nan, False)[codes], _NULL_HASH, result)
    return result
