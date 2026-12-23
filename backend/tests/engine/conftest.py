from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pandas as pd
import pytest

from datasentinel_engine.ingestion import IngestOptions, Table, ingest_file
from datasentinel_engine.pipeline import Dataset

MakeDataset = Callable[..., Dataset]


@pytest.fixture
def make(tmp_path: Path) -> MakeDataset:
    """Turn a DataFrame or raw CSV text into an ingested dataset."""
    count = 0

    def build(
        data: pd.DataFrame | str | bytes, *, parquet: bool = False, options: IngestOptions | None = None
    ) -> Dataset:
        nonlocal count
        count += 1
        name = f"d{count}.{'parquet' if parquet else 'csv'}"
        source = tmp_path / name
        if isinstance(data, pd.DataFrame):
            if parquet:
                data.to_parquet(source, index=False)
            else:
                data.to_csv(source, index=False)
        else:
            source.write_bytes(data.encode() if isinstance(data, str) else data)
        target = tmp_path / f"{name}.stored"
        result = ingest_file(source, name, target, options=options)
        return Dataset(Table(target, result.columns), result)

    return build
