from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any, BinaryIO

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from datasentinel_engine.errors import EngineError
from datasentinel_engine.ingestion import IngestOptions, Table, ingest_file
from datasentinel_engine.ingestion.service import IngestResult, reading_key
from datasentinel_engine.schema import schema_fingerprint

from .. import storage
from ..config import get_settings
from ..errors import ApiError, conflict, not_found
from ..models import Analysis, Dataset, DatasetVersion, RunStatus, utcnow
from ..schemas import DatasetOut, DatasetStatus, VersionOut, VersionSummary
from ..security import Caller
from .common import as_uuid, audit


@lru_cache
def _slots() -> BoundedSemaphore:
    return BoundedSemaphore(get_settings().concurrent_uploads)


@contextmanager
def _parsing_slot(wait_seconds: float = 60) -> Iterator[None]:
    """Parsing a large file takes a multiple of its size in memory, so only a
    few files are parsed at once and the others wait their turn."""
    if not _slots().acquire(timeout=wait_seconds):
        raise ApiError(503, "busy", "Other uploads are being processed. Try again in a minute.", {"Retry-After": "60"})
    try:
        yield
    finally:
        _slots().release()


STATUS: dict[str | None, DatasetStatus] = {
    "PASS": "healthy", "WARNING": "attention", "BLOCK": "blocked", None: "not_evaluated",
}  # fmt: skip


@dataclass
class Upload:
    stream: BinaryIO
    filename: str
    options: IngestOptions
    source: str = ""
    note: str = ""


def find_dataset(session: Session, caller: Caller, key: str | uuid.UUID, *, lock: bool = False) -> Dataset:
    query = select(Dataset).where(Dataset.workspace_id == caller.workspace_id)
    identifier = key if isinstance(key, uuid.UUID) else as_uuid(key)
    if identifier is not None:
        query = query.where(Dataset.id == identifier)
    else:
        query = query.where(func.lower(Dataset.name) == str(key).lower(), Dataset.archived_at.is_(None))
    dataset = session.scalar(query.with_for_update() if lock else query)
    if dataset is None:
        raise not_found(f"Dataset '{key}'")
    return dataset


def find_version(session: Session, caller: Caller, version_id: uuid.UUID) -> DatasetVersion:
    version = session.scalar(
        select(DatasetVersion)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .where(DatasetVersion.id == version_id, Dataset.workspace_id == caller.workspace_id)
    )
    if version is None:
        raise not_found("Dataset version")
    return version


def open_table(version: DatasetVersion) -> Table:
    path = storage.table_path(version.storage_key)
    if not path.is_file():
        raise ApiError(410, "file_missing", "The stored file of this version is no longer available.")
    return Table(path, IngestResult.model_validate(version.ingest).columns)


def latest_decisions(session: Session, dataset_ids: list[uuid.UUID]) -> dict[uuid.UUID, Any]:
    """The newest completed gate decision of each dataset, for its latest version only."""
    if not dataset_ids:
        return {}
    newest = (
        select(DatasetVersion.dataset_id, func.max(DatasetVersion.number).label("number"))
        .where(DatasetVersion.dataset_id.in_(dataset_ids))
        .group_by(DatasetVersion.dataset_id)
        .subquery()
    )
    rows = session.execute(
        select(DatasetVersion.dataset_id, Analysis.id, Analysis.decision, Analysis.quality_score, Analysis.completed_at)
        .join(DatasetVersion, Analysis.dataset_version_id == DatasetVersion.id)
        .join(newest, (newest.c.dataset_id == DatasetVersion.dataset_id) & (newest.c.number == DatasetVersion.number))
        .where(Analysis.status == RunStatus.COMPLETED, Analysis.decision.is_not(None))
        .order_by(DatasetVersion.dataset_id, Analysis.completed_at.desc())
        .ext(distinct_on(DatasetVersion.dataset_id))
    )
    return {row.dataset_id: row for row in rows}


def datasets_out(session: Session, datasets: list[Dataset]) -> list[DatasetOut]:
    ids = [d.id for d in datasets]
    decisions = latest_decisions(session, ids)
    counts: dict[uuid.UUID, int] = {
        row[0]: row[1]
        for row in session.execute(
            select(DatasetVersion.dataset_id, func.count())
            .where(DatasetVersion.dataset_id.in_(ids))
            .group_by(DatasetVersion.dataset_id)
        )
    }
    newest = {
        v.dataset_id: v
        for v in session.scalars(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id.in_(ids))
            .order_by(DatasetVersion.dataset_id, DatasetVersion.number.desc())
            .ext(distinct_on(DatasetVersion.dataset_id))
        )
    }
    result = []
    for d in datasets:
        decision = decisions.get(d.id)
        result.append(
            DatasetOut(
                id=d.id, name=d.name, description=d.description, project=d.project, target_column=d.target_column,
                contract_id=d.contract_id, policy_id=d.policy_id, baseline_version_id=d.baseline_version_id,
                created_at=d.created_at, archived_at=d.archived_at, version_count=counts.get(d.id, 0),
                latest_version=VersionSummary.model_validate(newest[d.id]) if d.id in newest else None,
                status=STATUS[decision.decision if decision else None],
                quality_score=decision.quality_score if decision else None,
                last_analysis_id=decision.id if decision else None,
                last_analyzed_at=decision.completed_at if decision else None,
            )
        )  # fmt: skip
    return result


def dataset_out(session: Session, dataset: Dataset) -> DatasetOut:
    return datasets_out(session, [dataset])[0]


def version_out(version: DatasetVersion) -> VersionOut:
    return VersionOut(
        **VersionSummary.model_validate(version).model_dump(),
        ingest=IngestResult.model_validate(version.ingest),
        profiled=version.profile is not None,
    )


def check_name(session: Session, caller: Caller, name: str, ignore: uuid.UUID | None = None) -> None:
    query = select(Dataset.id).where(
        Dataset.workspace_id == caller.workspace_id,
        func.lower(Dataset.name) == name.lower(),
        Dataset.archived_at.is_(None),
    )
    if session.scalar(query.where(Dataset.id != ignore) if ignore else query):
        raise conflict(f"A dataset named '{name}' already exists. Upload a new version to it instead.")


def check_target(version: DatasetVersion, column: str | None) -> None:
    if column and column not in {c["name"] for c in version.ingest["columns"]}:
        raise ApiError(422, "unknown_column", f"There is no column named '{column}' in this dataset.")


def create_dataset(
    session: Session, caller: Caller, upload: Upload, *, name: str, description: str, project: str, target: str | None
) -> tuple[Dataset, DatasetVersion]:
    check_name(session, caller, name)
    dataset = Dataset(
        workspace_id=caller.workspace_id, name=name, description=description, project=project,
        target_column=target, created_by=caller.user.id,
    )  # fmt: skip
    session.add(dataset)
    session.flush()
    version, _ = add_version(session, caller, dataset, upload)
    try:
        check_target(version, target)
    except ApiError:
        storage.remove(storage.root() / version.storage_key)
        raise
    return dataset, version


def add_version(
    session: Session, caller: Caller, dataset: Dataset, upload: Upload, parent_id: uuid.UUID | None = None
) -> tuple[DatasetVersion, bool]:
    """Store and ingest a file. Returns the version and whether it already existed.

    The caller must hold a lock on ``dataset`` (or have just created it).
    """
    settings = get_settings()
    version_id = uuid.uuid4()
    folder, key = storage.new_folder(caller.workspace_id, version_id)
    # Keep only the final name component; it is shown, never used as a path.
    filename = Path(upload.filename.replace("\\", "/")).name[:255] or "upload"
    try:
        original = folder / "original"
        size, sha = storage.save_stream(upload.stream, original, settings.max_upload_bytes)
        versions = list(dataset.versions)
        how = reading_key(original, filename, upload.options)
        existing = next((v for v in versions if (v.sha256, v.reading_key) == (sha, how)), None)
        if existing is not None:
            storage.remove(folder)
            return existing, True
        with _parsing_slot():
            result = ingest_file(
                original, filename, folder / "table.parquet", options=upload.options, limits=settings.ingest_limits
            )
        if parent_id is not None and parent_id not in {v.id for v in versions}:
            raise ApiError(422, "invalid_parent", "The parent must be a version of the same dataset.")
        version = DatasetVersion(
            id=version_id, dataset_id=dataset.id, number=versions[0].number + 1 if versions else 1,
            parent_version_id=parent_id or (versions[0].id if versions else None),
            sha256=sha, reading_key=how, schema_fingerprint=schema_fingerprint(result.columns), filename=filename,
            file_format=result.file_format, size_bytes=size, row_count=result.row_count,
            column_count=len(result.columns), storage_key=key, ingest=result.model_dump(mode="json"),
            source=upload.source, note=upload.note, created_by=caller.user.id,
        )  # fmt: skip
        session.add(version)
        session.flush()
        audit(
            session, caller, "dataset.uploaded", "dataset", dataset.id,
            f"Uploaded '{dataset.name}' v{version.number}: {result.row_count:,} rows, {len(result.columns)} columns.",
        )  # fmt: skip
        session.flush()
        session.expire(dataset, ["versions"])
        return version, False
    except EngineError as error:
        storage.remove(folder)
        # Rejected files are worth a trace even though nothing is stored.
        session.rollback()
        audit(session, caller, "dataset.rejected", "dataset", None, f"Refused '{filename}': {error.code}.")
        session.commit()
        raise
    except BaseException:
        storage.remove(folder)
        raise


def restore(session: Session, caller: Caller, dataset: Dataset) -> None:
    if dataset.archived_at is not None:
        check_name(session, caller, dataset.name)
        dataset.archived_at = None
        audit(session, caller, "dataset.restored", "dataset", dataset.id, f"Restored '{dataset.name}'.")


def archive(session: Session, caller: Caller, dataset: Dataset) -> None:
    if dataset.archived_at is None:
        dataset.archived_at = utcnow()
        audit(session, caller, "dataset.archived", "dataset", dataset.id, f"Archived '{dataset.name}'.")
