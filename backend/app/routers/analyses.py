from __future__ import annotations

import re
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response

from datasentinel_engine.gate import GateDecision
from datasentinel_engine.pipeline import AnalysisResult
from datasentinel_engine.report import to_html, to_markdown
from datasentinel_engine.types import Model

from ..errors import conflict
from ..models import Analysis, AnalysisKind, RunStatus
from ..queue import wake_worker
from ..schemas import AnalysisIn, AnalysisOut, AnalysisSummary, DocumentRef, Page, RuleRowsOut, VersionRef
from ..security import Editor, SessionDep, Viewer
from ..services import analyses
from .datasets import Limit, Offset

router = APIRouter(tags=["Analyses"])


class DecisionOut(Model):
    """The machine-readable release decision, with everything needed to trace it."""

    analysis_id: uuid.UUID
    analysed_at: str
    completed_at: str
    engine_version: str
    dataset: VersionRef
    reference: VersionRef | None
    contract: DocumentRef | None
    policy: DocumentRef | None
    config: dict[str, object]
    decision: GateDecision
    #: What the decision means and what to do first, in a few sentences.
    in_plain_words: list[str]


def _finished(analysis: Analysis) -> AnalysisResult:
    if analysis.status != RunStatus.COMPLETED:
        raise conflict(f"The analysis is {analysis.status}. A report needs a completed analysis.")
    if analysis.kind == AnalysisKind.PROFILE:
        raise conflict("A profile run has no decision or report. Run a full analysis.")
    return AnalysisResult.model_validate(analysis.result)


@router.get("/analyses")
def list_analyses(
    caller: Viewer,
    session: SessionDep,
    dataset_id: uuid.UUID | None = None,
    kind: Annotated[list[AnalysisKind] | None, Query()] = None,
    decision: Literal["PASS", "WARNING", "BLOCK"] | None = None,
    status: RunStatus | None = None,
    include_profiles: bool = False,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AnalysisSummary]:
    """Newest first. Automatic profile runs are hidden unless asked for."""
    return analyses.list_analyses(
        session, caller, dataset_id=dataset_id, kinds=kind, decision=decision, status=status,
        include_profiles=include_profiles, limit=limit, offset=offset,
    )  # fmt: skip


@router.post("/analyses", status_code=202)
def create_analysis(body: AnalysisIn, caller: Editor, session: SessionDep) -> AnalysisSummary:
    """Queue an analysis and return at once. Poll ``GET /analyses/{id}``."""
    analysis = analyses.request_analysis(session, caller, body)
    session.commit()
    wake_worker()
    return analyses.summary(analyses.find(session, caller, analysis.id))


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: uuid.UUID, caller: Viewer, session: SessionDep) -> AnalysisOut:
    return analyses.detail(analyses.find(session, caller, analysis_id, with_result=True))


@router.get("/analyses/{analysis_id}/status")
def get_status(analysis_id: uuid.UUID, caller: Viewer, session: SessionDep) -> AnalysisSummary:
    """The analysis without its result: cheap to poll."""
    return analyses.summary(analyses.find(session, caller, analysis_id))


@router.get("/analyses/{analysis_id}/decision")
def get_decision(analysis_id: uuid.UUID, caller: Viewer, session: SessionDep) -> DecisionOut:
    a = analyses.find(session, caller, analysis_id, with_result=True)
    result = _finished(a)
    s = analyses.summary(a)
    return DecisionOut(
        analysis_id=a.id, analysed_at=a.as_of.isoformat(),
        completed_at=a.completed_at.isoformat() if a.completed_at else "",
        engine_version=a.engine_version, dataset=s.dataset, reference=s.reference, contract=s.contract,
        policy=s.policy, config=a.config, decision=result.decision,
        in_plain_words=result.summary,
    )  # fmt: skip


@router.get("/analyses/{analysis_id}/rules/{rule_id}/rows")
def get_rule_rows(
    analysis_id: uuid.UUID,
    rule_id: str,
    caller: Viewer,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=10_000)] = 1_000,
    offset: Offset = 0,
) -> RuleRowsOut:
    """All row numbers that break a rule, so that one bad record can be found again."""
    a = analyses.find(session, caller, analysis_id, with_result=True)
    _finished(a)
    rows = analyses.rule_rows(a, rule_id)
    return RuleRowsOut(
        analysis_id=a.id,
        rule_id=rule_id,
        rows=rows[offset : offset + limit],
        total=len(rows),
        limit=limit,
        offset=offset,
    )


@router.get("/analyses/{analysis_id}/report", response_class=Response)
def get_report(
    analysis_id: uuid.UUID,
    caller: Viewer,
    session: SessionDep,
    format: Literal["html", "markdown", "json"] = "html",
    download: bool = False,
) -> Response:
    a = analyses.find(session, caller, analysis_id, with_result=True)
    result, context = _finished(a), analyses.report_context(a)
    if format == "json":
        content, media, suffix = result.model_dump_json(indent=2), "application/json", "json"
    elif format == "markdown":
        content, media, suffix = to_markdown(result, context), "text/markdown", "md"
    else:
        content, media, suffix = to_html(result, context), "text/html", "html"
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", context.dataset).strip("-") or "dataset"
    disposition = "attachment" if download else "inline"
    return Response(
        content,
        media_type=f"{media}; charset=utf-8",
        headers={
            "Content-Disposition": f'{disposition}; filename="{name}-v{context.version}-report.{suffix}"',
            # The report is static; nothing in it may run or load anything.
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        },
    )


@router.post("/analyses/{analysis_id}/retry", status_code=202)
def retry_analysis(analysis_id: uuid.UUID, caller: Editor, session: SessionDep) -> AnalysisSummary:
    analysis = analyses.retry(session, caller, analyses.find(session, caller, analysis_id))
    session.commit()
    wake_worker()
    return analyses.summary(analyses.find(session, caller, analysis.id))


@router.post("/analyses/{analysis_id}/cancel")
def cancel_analysis(analysis_id: uuid.UUID, caller: Editor, session: SessionDep) -> AnalysisSummary:
    analysis = analyses.find(session, caller, analysis_id)
    analyses.cancel(session, caller, analysis)
    session.commit()
    return analyses.summary(analysis)
