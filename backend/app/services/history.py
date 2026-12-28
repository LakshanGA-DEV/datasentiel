"""How a dataset developed over its versions, read from stored results."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from datasentinel_engine.profiling import ColumnProfile

from ..models import Analysis, AnalysisKind, Dataset, DatasetVersion, RunStatus
from ..schemas import ColumnPoint, HistoryOut, HistoryPoint

#: Profiles are large. The newest versions are what a trend is about.
MAX_VERSIONS = 60


def _column_point(version: DatasetVersion, name: str) -> ColumnPoint | None:
    raw = next((c for c in (version.profile or {}).get("columns", []) if c["name"] == name), None)
    if raw is None:
        return None
    c = ColumnProfile.model_validate(raw)
    top = c.categorical.top_values[0] if c.categorical and c.categorical.top_values else None
    return ColumnPoint(
        number=version.number, logical_type=c.logical_type, missing_fraction=c.missing_fraction,
        unique_count=c.unique_count, placeholders=c.hidden_missing,
        median=c.numeric.median if c.numeric else None,
        low=c.numeric.quantiles.get("p5") if c.numeric else None,
        high=c.numeric.quantiles.get("p95") if c.numeric else None,
        top_value=top.value if top else None, top_fraction=top.fraction if top else None,
    )  # fmt: skip


def build(session: Session, dataset: Dataset, column: str | None) -> HistoryOut:
    versions = list(
        session.scalars(
            select(DatasetVersion)
            .where(DatasetVersion.dataset_id == dataset.id)
            .order_by(DatasetVersion.number.desc())
            .limit(MAX_VERSIONS)
        )
    )[::-1]
    latest = {
        row.dataset_version_id: row
        for row in session.execute(
            select(
                Analysis.dataset_version_id, Analysis.id, Analysis.decision, Analysis.quality_score,
                Analysis.result["scores"]["dimensions"].label("dimensions"),
                Analysis.result["drift"]["classification"].astext.label("drift"),
            )
            .where(
                Analysis.dataset_version_id.in_([v.id for v in versions]),
                Analysis.status == RunStatus.COMPLETED, Analysis.kind == AnalysisKind.FULL,
            )
            .order_by(Analysis.dataset_version_id, Analysis.completed_at.desc())
            .ext(distinct_on(Analysis.dataset_version_id))
        )
    }  # fmt: skip
    points = []
    for v in versions:
        run, profile = latest.get(v.id), v.profile or {}
        points.append(
            HistoryPoint(
                version_id=v.id, number=v.number, created_at=v.created_at, row_count=v.row_count,
                column_count=v.column_count, missing_fraction=profile.get("missing_fraction"),
                duplicate_fraction=profile.get("duplicate_fraction"), analysis_id=run.id if run else None,
                decision=run.decision if run else None, quality_score=run.quality_score if run else None,
                drift=run.drift if run else None,
                dimensions={d["name"]: d["score"] for d in run.dimensions} if run and run.dimensions else {},
            )
        )  # fmt: skip
    names = [c["name"] for c in versions[-1].ingest["columns"]] if versions else []
    series = [p for v in versions if column and (p := _column_point(v, column))]
    return HistoryOut(dataset_id=dataset.id, points=points, columns=names, column=column, series=series)
