from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, UploadFile
from sqlalchemy import or_, select

from datasentinel_engine.cleaning import CleaningPlan, cleaning_plan
from datasentinel_engine.ingestion import IngestOptions
from datasentinel_engine.profiling import DatasetProfile
from datasentinel_engine.types import clip_text

from ..config import get_settings
from ..errors import ApiError, conflict
from ..models import Contract, Dataset, DatasetVersion, Policy
from ..queue import wake_worker
from ..schemas import (
    ContractOut,
    DatasetOut,
    DatasetUpdate,
    ErasureIn,
    ErasurePreview,
    HistoryOut,
    LineageOut,
    LinkIn,
    LinkOut,
    Page,
    PreviewOut,
    ProfileOut,
    UploadOut,
    VersionOut,
    VersionSummary,
)  # fmt: skip
from ..security import Caller, Editor, Owner, SessionDep, Viewer, limit_rate
from ..services import analyses, datasets, documents, erasure, history, lineage
from ..services.common import audit, like, paginate

router = APIRouter(tags=["Datasets"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


TextColumns = Annotated[
    list[str],
    Form(max_length=1_000, description="CSV columns to keep exactly as written, such as labels. Only an empty cell is missing."),
]  # fmt: skip


def _upload(
    file: UploadFile, encoding: str, delimiter: str | None, text_columns: list[str], source: str, note: str
) -> datasets.Upload:
    return datasets.Upload(
        stream=file.file, filename=file.filename or "", source=source, note=note,
        options=IngestOptions(
            encoding=encoding, delimiter={"tab": "\t", "": None}.get(delimiter or "", delimiter),
            text_columns=[name.strip() for name in text_columns if name.strip()],
        ),
    )  # fmt: skip


def _finish_upload(
    session: SessionDep, caller: Caller, dataset: Dataset, version: DatasetVersion, duplicate: bool
) -> UploadOut:
    profile = None if duplicate else analyses.request_profile(session, caller, version, dataset.target_column)
    session.commit()
    if profile:
        wake_worker()
    return UploadOut(
        dataset=datasets.dataset_out(session, dataset),
        version=datasets.version_out(version),
        deduplicated=duplicate,
        profile_analysis_id=profile.id if profile else None,
    )


@router.get("/datasets")
def list_datasets(
    caller: Viewer,
    session: SessionDep,
    search: str = "",
    project: str | None = None,
    status: Literal["healthy", "attention", "blocked", "not_evaluated"] | None = None,
    archived: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[DatasetOut]:
    query = select(Dataset).where(Dataset.workspace_id == caller.workspace_id).order_by(Dataset.created_at.desc())
    query = query.where(Dataset.archived_at.is_not(None) if archived else Dataset.archived_at.is_(None))
    if search:
        query = query.where(or_(Dataset.name.ilike(like(search)), Dataset.description.ilike(like(search))))
    if project:
        query = query.where(Dataset.project == project)
    if status:
        # The status comes from the newest decision, so filter on the result.
        ids = list(session.scalars(query.with_only_columns(Dataset.id)))
        found = datasets.latest_decisions(session, ids)
        keep = [i for i in ids if datasets.STATUS[found[i].decision if i in found else None] == status]
        query = query.where(Dataset.id.in_(keep))
    items, total = paginate(session, query, limit, offset)
    return Page(items=datasets.datasets_out(session, items), total=total, limit=limit, offset=offset)


@router.get("/projects")
def projects(caller: Viewer, session: SessionDep) -> list[str]:
    """Project names in use."""
    return list(
        session.scalars(
            select(Dataset.project)
            .where(Dataset.workspace_id == caller.workspace_id, Dataset.archived_at.is_(None))
            .distinct()
            .order_by(Dataset.project)
        )
    )


@router.post("/datasets", status_code=201)
def upload_dataset(
    caller: Editor,
    session: SessionDep,
    file: Annotated[UploadFile, File(description="A .csv or .parquet file")],
    name: Annotated[str, Form(max_length=120)] = "",
    description: Annotated[str, Form(max_length=2000)] = "",
    project: Annotated[str, Form(max_length=80)] = "default",
    target_column: Annotated[str | None, Form(max_length=300)] = None,
    source: Annotated[str, Form(max_length=300)] = "",
    note: Annotated[str, Form(max_length=2000)] = "",
    encoding: Annotated[str, Form(max_length=20)] = "utf-8",
    delimiter: Annotated[str | None, Form(max_length=3)] = None,
    text_columns: TextColumns = [],  # noqa: B006  (FastAPI copies it)
) -> UploadOut:
    """Create a dataset from its first file. Profiling starts by itself."""
    limit_rate(f"upload:{caller.user.id}", get_settings().uploads_per_minute)
    dataset, version = datasets.create_dataset(
        session, caller, _upload(file, encoding, delimiter, text_columns, source, note),
        name=name.strip() or Path(file.filename or "dataset").stem[:120] or "dataset",
        description=description, project=project.strip() or "default", target=target_column or None,
    )  # fmt: skip
    return _finish_upload(session, caller, dataset, version, duplicate=False)


@router.get("/datasets/{dataset}")
def get_dataset(dataset: str, caller: Viewer, session: SessionDep) -> DatasetOut:
    """``dataset`` is an id or a name."""
    return datasets.dataset_out(session, datasets.find_dataset(session, caller, dataset))


@router.patch("/datasets/{dataset_id}")
def update_dataset(dataset_id: uuid.UUID, body: DatasetUpdate, caller: Editor, session: SessionDep) -> DatasetOut:
    """Change details and release settings. Send ``null`` to clear a setting."""
    dataset = datasets.find_dataset(session, caller, dataset_id, lock=True)
    changes = body.model_dump(exclude_unset=True)
    for field in ("name", "description", "project"):
        if field in changes and changes[field] is None:
            raise ApiError(422, "validation_error", f"{field}: this cannot be empty.")
    if "name" in changes:
        datasets.check_name(session, caller, changes["name"], ignore=dataset.id)
    if changes.get("contract_id"):
        documents.find(session, caller, Contract, changes["contract_id"])
    if changes.get("policy_id"):
        documents.find(session, caller, Policy, changes["policy_id"])
    if changes.get("baseline_version_id"):
        datasets.find_version(session, caller, changes["baseline_version_id"])
    if changes.get("target_column"):
        datasets.check_target(dataset.versions[0], changes["target_column"])
    for field, value in changes.items():
        setattr(dataset, field, value or None if field == "target_column" else value)
    if changes:
        audit(
            session, caller, "dataset.updated", "dataset", dataset.id,
            f"Changed {', '.join(sorted(changes)).replace('_', ' ')} of '{dataset.name}'.",
        )  # fmt: skip
    session.commit()
    return datasets.dataset_out(session, dataset)


@router.delete("/datasets/{dataset_id}", status_code=204)
def archive_dataset(dataset_id: uuid.UUID, caller: Editor, session: SessionDep) -> None:
    """Archive a dataset. Its versions and analyses remain readable."""
    datasets.archive(session, caller, datasets.find_dataset(session, caller, dataset_id))
    session.commit()


@router.post("/datasets/{dataset_id}/restore")
def restore_dataset(dataset_id: uuid.UUID, caller: Editor, session: SessionDep) -> DatasetOut:
    """Bring an archived dataset back."""
    dataset = datasets.find_dataset(session, caller, dataset_id, lock=True)
    datasets.restore(session, caller, dataset)
    session.commit()
    return datasets.dataset_out(session, dataset)


@router.get("/datasets/{dataset_id}/erasure")
def preview_erasure(dataset_id: uuid.UUID, caller: Owner, session: SessionDep) -> ErasurePreview:
    """What erasing the dataset would remove. Changes nothing."""
    return erasure.preview(session, datasets.find_dataset(session, caller, dataset_id))


@router.post("/datasets/{dataset_id}/erasure")
def erase_dataset(dataset_id: uuid.UUID, body: ErasureIn, caller: Owner, session: SessionDep) -> ErasurePreview:
    """Delete the dataset, its files, versions and analyses for good. Owners only."""
    dataset = datasets.find_dataset(session, caller, dataset_id, lock=True)
    return erasure.erase(session, caller, dataset, body.confirm)


@router.get("/datasets/{dataset_id}/history")
def get_history(dataset_id: uuid.UUID, caller: Viewer, session: SessionDep, column: str | None = None) -> HistoryOut:
    """Size, quality and drift of each version, oldest first. Name a ``column`` to follow it as well."""
    return history.build(session, datasets.find_dataset(session, caller, dataset_id), column)


@router.get("/datasets/{dataset_id}/versions")
def list_versions(
    dataset_id: uuid.UUID, caller: Viewer, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> Page[VersionSummary]:
    datasets.find_dataset(session, caller, dataset_id)
    query = select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.number.desc())
    items, total = paginate(session, query, limit, offset)
    return Page(items=[VersionSummary.model_validate(v) for v in items], total=total, limit=limit, offset=offset)


@router.post("/datasets/{dataset_id}/versions", status_code=201)
def upload_version(
    dataset_id: uuid.UUID,
    caller: Editor,
    session: SessionDep,
    file: Annotated[UploadFile, File()],
    parent_version_id: Annotated[uuid.UUID | None, Form()] = None,
    source: Annotated[str, Form(max_length=300)] = "",
    note: Annotated[str, Form(max_length=2000)] = "",
    encoding: Annotated[str, Form(max_length=20)] = "utf-8",
    delimiter: Annotated[str | None, Form(max_length=3)] = None,
    text_columns: TextColumns = [],  # noqa: B006  (FastAPI copies it)
) -> UploadOut:
    """Add a version. The same file content is never stored twice."""
    limit_rate(f"upload:{caller.user.id}", get_settings().uploads_per_minute)
    dataset = datasets.find_dataset(session, caller, dataset_id, lock=True)
    if dataset.archived_at:
        raise conflict("The dataset is archived.")
    version, duplicate = datasets.add_version(
        session, caller, dataset, _upload(file, encoding, delimiter, text_columns, source, note), parent_version_id
    )
    return _finish_upload(session, caller, dataset, version, duplicate)


@router.get("/dataset-versions/{version_id}")
def get_version(version_id: uuid.UUID, caller: Viewer, session: SessionDep) -> VersionOut:
    return datasets.version_out(datasets.find_version(session, caller, version_id))


@router.get("/dataset-versions/{version_id}/preview")
def preview(
    version_id: uuid.UUID,
    caller: Viewer,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 25,
    offset: Offset = 0,
) -> PreviewOut:
    version = datasets.find_version(session, caller, version_id)
    table = datasets.open_table(version)
    rows = [{k: clip_text(v, 200) for k, v in row.items()} for row in table.head(limit, offset)]
    return PreviewOut(columns=table.column_names, rows=rows, offset=offset, total_rows=version.row_count)


@router.get("/dataset-versions/{version_id}/profile")
def profile(version_id: uuid.UUID, caller: Viewer, session: SessionDep) -> ProfileOut:
    version = datasets.find_version(session, caller, version_id)
    if version.profile is None:
        raise ApiError(409, "not_ready", "The profile is not ready yet. Profiling starts after each upload.")
    return ProfileOut(version_id=version.id, profile=DatasetProfile.model_validate(version.profile))


@router.get("/dataset-versions/{version_id}/cleaning")
def get_cleaning_plan(version_id: uuid.UUID, caller: Viewer, session: SessionDep) -> CleaningPlan:
    """Repairs for the problems in the profile, as a pandas script to run on your own copy."""
    version = datasets.find_version(session, caller, version_id)
    if version.profile is None:
        raise ApiError(409, "not_ready", "The profile is not ready yet. Profiling starts after each upload.")
    return cleaning_plan(
        DatasetProfile.model_validate(version.profile),
        f"{version.dataset.name} v{version.number}",
        version.ingest.get("delimiter"),
        version.ingest.get("encoding"),
    )


@router.post("/dataset-versions/{version_id}/contract-draft", status_code=201)
def draft_contract(
    version_id: uuid.UUID, caller: Editor, session: SessionDep, name: Annotated[str, Query(max_length=120)] = ""
) -> ContractOut:
    """Create a contract that describes this version. Review it before use."""
    version = datasets.find_version(session, caller, version_id)
    contract = documents.create_draft(session, caller, version, name.strip() or f"{version.dataset.name} contract")
    session.commit()
    return documents.contract_out(contract)


@router.get("/datasets/{dataset_id}/lineage")
def get_lineage(dataset_id: uuid.UUID, caller: Viewer, session: SessionDep) -> LineageOut:
    return lineage.build(session, datasets.find_dataset(session, caller, dataset_id))


@router.post("/dataset-versions/{version_id}/links", status_code=201)
def add_link(version_id: uuid.UUID, body: LinkIn, caller: Editor, session: SessionDep) -> LinkOut:
    """Record a source, transformation, experiment or model connected to a version."""
    version = datasets.find_version(session, caller, version_id)
    link = lineage.add_link(session, caller, version, body)
    session.commit()
    return LinkOut.model_validate(link)


@router.delete("/lineage-links/{link_id}", status_code=204)
def remove_link(link_id: uuid.UUID, caller: Editor, session: SessionDep) -> None:
    lineage.remove_link(session, caller, link_id)
    session.commit()
