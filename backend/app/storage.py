"""File store. Paths are built from generated ids, never from user input."""

from __future__ import annotations

import hashlib
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO

from datasentinel_engine.errors import LimitExceededError

from .config import get_settings


def root() -> Path:
    return get_settings().data_dir.resolve()


def new_folder(workspace_id: uuid.UUID, version_id: uuid.UUID) -> tuple[Path, str]:
    key = f"{workspace_id}/{version_id}"
    folder = root() / key
    folder.mkdir(parents=True, exist_ok=False)
    return folder, key


def table_path(storage_key: str) -> Path:
    path = (root() / storage_key / "table.parquet").resolve()
    if not path.is_relative_to(root()):
        raise ValueError("Storage key points outside the data directory.")
    return path


def save_stream(source: BinaryIO, destination: Path, limit: int) -> tuple[int, str]:
    """Copy in chunks while hashing. Returns the size and SHA-256."""
    sha, size = hashlib.sha256(), 0
    with destination.open("wb") as handle:
        while chunk := source.read(1 << 20):
            size += len(chunk)
            if size > limit:
                raise LimitExceededError(f"The file is larger than the limit of {limit / 1024**2:,.0f} MB.")
            sha.update(chunk)
            handle.write(chunk)
    return size, sha.hexdigest()


def remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
