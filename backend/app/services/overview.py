"""Numbers for the Command Center. Everything is counted from stored rows."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from ..models import Analysis, AnalysisKind, ApiKey, AuditEvent, Dataset, DatasetVersion, Job, RunStatus, utcnow
from ..schemas import (
    AuditOut,
    Counted,
    LatestDrift,
    LatestQuality,
    NotificationOut,
    NotificationsOut,
    OverviewOut,
    QueueState,
    SetupOut,
    TrendPoint,
)  # fmt: skip
from ..security import Caller
from .analyses import WITH_NAMES, summary
from .datasets import STATUS, latest_decisions

_BUCKETS = [(0, 60), (60, 70), (70, 80), (80, 90), (90, 100.01)]


def _count(session: Session, column: Any, where: list[Any], created: Any, since: datetime) -> Counted:
    total, recent = session.execute(
        select(func.count(column), func.count(column).filter(created >= since)).where(*where)
    ).one()
    return Counted(total=total, new_in_range=recent)


def build(session: Session, caller: Caller, days: int) -> OverviewOut:
    since = utcnow() - timedelta(days=days)
    mine = Dataset.workspace_id == caller.workspace_id
    active = [mine, Dataset.archived_at.is_(None)]
    ids = list(session.scalars(select(Dataset.id).where(*active)))
    decisions = latest_decisions(session, ids)
    states = [STATUS[decisions[i].decision if i in decisions else None] for i in ids]
    scores = [d.quality_score for d in decisions.values() if d.quality_score is not None]

    judged = [
        Analysis.workspace_id == caller.workspace_id,
        Analysis.kind != AnalysisKind.PROFILE,
    ]
    done = [*judged, Analysis.status == RunStatus.COMPLETED]
    base = select(Analysis).options(*WITH_NAMES)
    recent = session.scalars(base.where(*judged).order_by(Analysis.created_at.desc()).limit(8)).unique().all()

    latest = session.scalar(
        base.options(undefer(Analysis.result))
        .where(*done, Analysis.kind == AnalysisKind.FULL)
        .order_by(Analysis.completed_at.desc())
        .limit(1)
    )
    with_drift = session.scalar(
        base.options(undefer(Analysis.result))
        .where(*done, Analysis.reference_version_id.is_not(None))
        .order_by(Analysis.completed_at.desc())
        .limit(1)
    )
    drift = None
    if with_drift is not None and with_drift.result and with_drift.result.get("drift"):
        body = with_drift.result["drift"]
        features = body["features"]
        ks = [
            t["statistic"] for f in features for t in f["tests"]
            if t["name"].startswith("Kolmogorov") and t["statistic"] is not None
        ]  # fmt: skip
        plotted = [f for f in features if f["distribution"]]
        drift = LatestDrift(
            analysis=summary(with_drift),
            classification=body["classification"],
            compared=body["compared_features"],
            drifted=len(body["significant_features"]) + len(body["potential_features"]),
            relations_changed=len(body.get("relationships", [])),
            max_psi=max((f["psi"] for f in features if f["psi"] is not None), default=None),
            max_ks=max(ks, default=None),
            top_feature=next((f for f in plotted if f["kind"] == "numeric"), plotted[0] if plotted else None),
        )

    alerts = session.scalars(
        base.where(
            *done, Analysis.completed_at >= since, Analysis.reference_version_id.is_not(None),
            Analysis.result["drift"]["classification"].astext.in_(["significant_drift", "potential_drift"]),
        ).order_by(Analysis.completed_at.desc()).limit(5)
    ).unique()  # fmt: skip
    # The newest 500 points, returned oldest first for the chart.
    trend = session.scalars(
        base.where(*done, Analysis.completed_at >= since, Analysis.quality_score.is_not(None))
        .order_by(Analysis.completed_at.desc())
        .limit(500)
    ).unique().all()  # fmt: skip
    queued, running, heartbeat = session.execute(
        select(
            func.count().filter(Job.status == RunStatus.QUEUED),
            func.count().filter(Job.status == RunStatus.RUNNING),
            func.max(Job.heartbeat_at),
        )
        .join(Analysis, Job.analysis_id == Analysis.id)
        .where(Analysis.workspace_id == caller.workspace_id)
    ).one()
    failed = session.scalar(
        select(func.count()).where(
            Analysis.workspace_id == caller.workspace_id, Analysis.status == RunStatus.FAILED,
            Analysis.created_at >= since,
        )
    )  # fmt: skip
    activity = session.scalars(
        select(AuditEvent).where(AuditEvent.workspace_id == caller.workspace_id).order_by(AuditEvent.id.desc()).limit(8)
    )
    return OverviewOut(
        days=days,
        datasets=_count(session, Dataset.id, active, Dataset.created_at, since),
        versions=_count(
            session, DatasetVersion.id, [DatasetVersion.dataset_id.in_(ids)], DatasetVersion.created_at, since
        ),
        analyses=_count(session, Analysis.id, done, Analysis.completed_at, since),
        healthy=states.count("healthy"),
        attention=states.count("attention"),
        blocked=states.count("blocked"),
        not_evaluated=states.count("not_evaluated"),
        score_buckets=[
            {"label": f"{low}–{min(100, int(high))}", "count": sum(low <= s < high for s in scores)}
            for low, high in _BUCKETS
        ],
        latest_quality=LatestQuality(analysis=summary(latest), scores=latest.result["scores"])
        if latest is not None and latest.result
        else None,
        latest_drift=drift,
        drift_alerts=[summary(a) for a in alerts],
        recent=[summary(a) for a in recent],
        trend=[
            TrendPoint(
                analysis_id=a.id, dataset_name=a.version.dataset.name, version=a.version.number,
                quality_score=a.quality_score or 0.0, decision=a.decision or "", completed_at=a.completed_at or a.created_at,
            )
            for a in reversed(trend)
        ],
        activity=[AuditOut.model_validate(e) for e in activity],
        setup=_setup(session, caller, active),
        queue=QueueState(queued=queued, running=running, failed_in_range=failed or 0, last_heartbeat=heartbeat),
    )  # fmt: skip


def _setup(session: Session, caller: Caller, active: list[Any]) -> SetupOut:
    """How far the workspace has come, for the first-steps list."""

    def exists(*where: Any) -> bool:
        return bool(session.scalar(select(func.count()).where(*where)))

    return SetupOut(
        dataset=exists(*active, Dataset.id.is_not(None)),
        contract=exists(*active, Dataset.contract_id.is_not(None)),
        baseline=exists(*active, Dataset.baseline_version_id.is_not(None)),
        analysis=exists(
            Analysis.workspace_id == caller.workspace_id, Analysis.kind == AnalysisKind.FULL,
            Analysis.status == RunStatus.COMPLETED,
        ),
        api_key=exists(ApiKey.workspace_id == caller.workspace_id, ApiKey.revoked_at.is_(None)),
    )  # fmt: skip


def notifications(session: Session, caller: Caller) -> NotificationsOut:
    """Analyses of the last 30 days that ended in a warning, a block or a failure."""
    read_at = caller.user.notifications_read_at
    rows = session.scalars(
        select(Analysis)
        .options(*WITH_NAMES)
        .where(
            Analysis.workspace_id == caller.workspace_id,
            Analysis.completed_at >= utcnow() - timedelta(days=30),
            Analysis.decision.in_(["WARNING", "BLOCK"]) | (Analysis.status == RunStatus.FAILED),
        )
        .order_by(Analysis.completed_at.desc())
        .limit(30)
    ).unique()
    items = []
    for a in rows:
        name = f"{a.version.dataset.name} v{a.version.number}"
        if a.status == RunStatus.FAILED:
            title, message, level = f"{name}: analysis failed", a.error_message or "Unknown error.", "failed"
        elif a.decision == "BLOCK":
            title, message, level = f"{name} is blocked", "A blocking policy was violated.", "block"
        else:
            title, message, level = f"{name} needs attention", "The analysis ended with warnings.", "warning"
        when = a.completed_at or a.created_at
        items.append(
            NotificationOut(
                analysis_id=a.id, title=title, message=message, level=level,
                unread=read_at is None or when > read_at, created_at=when,
            )
        )  # fmt: skip
    return NotificationsOut(unread=sum(i.unread for i in items), items=items)
