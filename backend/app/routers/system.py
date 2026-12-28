from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from redis.exceptions import RedisError
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import SQLAlchemyError

from datasentinel_engine import ENGINE_VERSION
from datasentinel_engine.ingestion import IngestOptions

from ..config import get_settings
from ..db import session_factory
from ..errors import ApiError
from ..models import Analysis, AuditEvent, Contract, Dataset, Policy, utcnow
from ..queue import get_redis, wake_worker
from ..schemas import AuditOut, DatasetOut, NotificationsOut, OverviewOut, Page, SearchHit
from ..security import Editor, Owner, SessionDep, Viewer
from ..services import analyses, datasets, overview
from ..services.common import as_uuid, like, paginate
from .datasets import Limit, Offset

router = APIRouter()
health = APIRouter(tags=["Health"])


@health.get("/healthz")
def alive() -> dict[str, str]:
    """The process is up."""
    return {"status": "ok", "engine_version": ENGINE_VERSION}


@health.get("/readyz")
def ready(response: Response) -> dict[str, Any]:
    """The service can do useful work. Redis is optional; PostgreSQL is not."""
    checks = {"database": "ok", "redis": "ok", "storage": "ok"}
    try:
        with session_factory()() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        checks["database"] = "unavailable"
    try:
        get_redis().ping()
    except RedisError:
        checks["redis"] = "unavailable"
    try:
        folder = get_settings().data_dir
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / ".probe"
        probe.write_text("ok")
        probe.unlink()
    except OSError:
        checks["storage"] = "unavailable"
    ok = checks["database"] == checks["storage"] == "ok"
    response.status_code = 200 if ok else 503
    return {"status": "ready" if ok else "not_ready", "checks": checks}


@router.get("/limits", tags=["Health"])
def limits(caller: Viewer) -> dict[str, Any]:
    """Upload limits, so that clients can check before sending."""
    s = get_settings()
    return {
        "max_upload_mb": s.max_upload_mb, "max_rows": s.max_rows, "max_columns": s.max_columns,
        "formats": ["csv", "parquet"], "engine_version": ENGINE_VERSION,
    }  # fmt: skip


@router.get("/overview", tags=["Overview"])
def get_overview(caller: Viewer, session: SessionDep, days: Annotated[int, Query(ge=1, le=365)] = 30) -> OverviewOut:
    return overview.build(session, caller, days)


@router.get("/notifications", tags=["Overview"])
def get_notifications(caller: Viewer, session: SessionDep) -> NotificationsOut:
    return overview.notifications(session, caller)


@router.post("/notifications/read", status_code=204, tags=["Overview"])
def read_notifications(caller: Viewer, session: SessionDep) -> None:
    caller.user.notifications_read_at = utcnow()
    session.commit()


@router.get("/search", tags=["Overview"])
def search(
    caller: Viewer, session: SessionDep, q: Annotated[str, Query(min_length=1, max_length=100)]
) -> list[SearchHit]:
    """Find datasets, contracts and policies by name, and analyses by id or dataset name."""
    hits: list[SearchHit] = []
    pattern = like(q.strip())
    for kind, label in ((Dataset, "dataset"), (Contract, "contract"), (Policy, "policy")):
        found: Any = session.scalars(
            select(kind)
            .where(
                kind.workspace_id == caller.workspace_id,
                kind.archived_at.is_(None),
                or_(kind.name.ilike(pattern), kind.description.ilike(pattern)),
            )
            .order_by(func.lower(kind.name))
            .limit(6)
        )
        hits += [
            SearchHit(type=label, id=item.id, title=item.name, subtitle=item.description[:120] or label.capitalize())
            for item in found
        ]
    identifier = as_uuid(q.strip())
    condition = Analysis.id == identifier if identifier else Dataset.name.ilike(pattern)
    from ..models import DatasetVersion

    rows = session.scalars(
        select(Analysis)
        .join(DatasetVersion, Analysis.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .where(Analysis.workspace_id == caller.workspace_id, Analysis.kind != "profile", condition)
        .options(*analyses.WITH_NAMES)
        .order_by(Analysis.created_at.desc())
        .limit(6)
    ).unique()
    hits += [
        SearchHit(
            type="analysis", id=a.id, title=f"{a.version.dataset.name} v{a.version.number}",
            subtitle=f"{a.kind.capitalize()} analysis · {a.decision or a.status}",
        )
        for a in rows
    ]  # fmt: skip
    return hits


@router.get("/audit-events", tags=["Overview"])
def audit_events(caller: Owner, session: SessionDep, limit: Limit = 50, offset: Offset = 0) -> Page[AuditOut]:
    query = select(AuditEvent).where(AuditEvent.workspace_id == caller.workspace_id).order_by(AuditEvent.id.desc())
    items, total = paginate(session, query, limit, offset)
    return Page(items=[AuditOut.model_validate(e) for e in items], total=total, limit=limit, offset=offset)


SAMPLES = [
    ("customers_v1_reference.csv", "Reference extract, used as the baseline"),
    ("customers_v2_healthy.csv", "Next extract from the same population"),
    ("customers_v3_drifted.csv", "Income and channel mix changed; usage partly missing"),
    ("customers_v4_broken.csv", "Duplicates, invalid values, missing income and malformed rows"),
    ("customers_v5_misaligned.csv", "Values on the wrong rows, and a column that gives the label away"),
]


@router.post("/samples", status_code=201, tags=["Datasets"])
def load_samples(caller: Editor, session: SessionDep) -> list[DatasetOut]:
    """Load the bundled synthetic files as real datasets. Nothing is precomputed."""
    folder = get_settings().sample_dir
    if not (folder / SAMPLES[0][0]).is_file():
        raise ApiError(404, "not_found", "The sample files are not installed on this server.")
    created = []
    dataset = None
    for name, note in SAMPLES:
        with (folder / name).open("rb") as handle:
            upload = datasets.Upload(handle, name, IngestOptions(), "synthetic generator", note)
            if dataset is None:
                dataset, version = datasets.create_dataset(
                    session, caller, upload, name="Sample customers", project="samples", target="churned",
                    description="Synthetic customer records in five versions, from clean to broken.",
                )  # fmt: skip
                dataset.baseline_version_id = version.id
                created.append(dataset)
            else:
                version, _ = datasets.add_version(session, caller, dataset, upload)
            analyses.request_profile(session, caller, version, dataset.target_column)
    with (folder / "orders_v1.parquet").open("rb") as handle:
        upload = datasets.Upload(handle, "orders_v1.parquet", IngestOptions(), "synthetic generator", "First extract")
        orders, version = datasets.create_dataset(
            session, caller, upload, name="Sample orders", project="samples", target=None,
            description="Synthetic order lines stored as Parquet.",
        )  # fmt: skip
        analyses.request_profile(session, caller, version, None)
        created.append(orders)
    session.commit()
    wake_worker()
    return datasets.datasets_out(session, created)
