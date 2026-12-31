from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload, undefer

from datasentinel_engine import ENGINE_VERSION
from datasentinel_engine.contracts import Contract as ContractBody
from datasentinel_engine.contracts import rows_breaking
from datasentinel_engine.gate import GatePolicy
from datasentinel_engine.ingestion.service import IngestResult
from datasentinel_engine.pipeline import AnalysisConfig, AnalysisResult, run_analysis
from datasentinel_engine.pipeline import Dataset as EngineDataset
from datasentinel_engine.profiling import PROFILE_VERSION, DatasetProfile
from datasentinel_engine.report import ReportContext

from ..errors import ApiError, conflict, not_found
from ..models import (
    Analysis,
    AnalysisKind,
    Contract,
    ContractVersion,
    Dataset,
    DatasetVersion,
    Job,
    Policy,
    PolicyVersion,
    RunStatus,
    utcnow,
)
from ..schemas import AnalysisIn, AnalysisOut, AnalysisSummary, DocumentRef, Page, VersionRef
from ..security import Caller
from . import documents
from .common import audit, paginate
from .datasets import find_dataset, find_version, open_table

log = logging.getLogger("datasentinel.analysis")

WITH_NAMES = (
    joinedload(Analysis.version).joinedload(DatasetVersion.dataset),
    joinedload(Analysis.reference).joinedload(DatasetVersion.dataset),
    joinedload(Analysis.contract_version).joinedload(ContractVersion.contract),
    joinedload(Analysis.policy_version).joinedload(PolicyVersion.policy),
    joinedload(Analysis.job),
)


def _version_ref(version: DatasetVersion) -> VersionRef:
    return VersionRef(
        dataset_id=version.dataset_id, dataset_name=version.dataset.name, version_id=version.id,
        number=version.number, sha256=version.sha256,
    )  # fmt: skip


def summary(a: Analysis) -> AnalysisSummary:
    c, p = a.contract_version, a.policy_version
    return AnalysisSummary(
        id=a.id, kind=AnalysisKind(a.kind), status=RunStatus(a.status), stage=a.stage,
        attempts=a.job.attempts if a.job else 0,
        dataset=_version_ref(a.version), reference=_version_ref(a.reference) if a.reference else None,
        contract=DocumentRef(id=c.contract_id, name=c.contract.name, version_id=c.id, number=c.number) if c else None,
        policy=DocumentRef(id=p.policy_id, name=p.policy.name, version_id=p.id, number=p.number) if p else None,
        decision=a.decision, quality_score=a.quality_score, decision_hash=a.decision_hash,
        error_code=a.error_code, error_message=a.error_message, engine_version=a.engine_version,
        created_at=a.created_at, started_at=a.started_at, completed_at=a.completed_at,
    )  # fmt: skip


def detail(a: Analysis) -> AnalysisOut:
    return AnalysisOut(
        **summary(a).model_dump(),
        config=AnalysisConfig.model_validate(a.config),
        as_of=a.as_of,
        result=AnalysisResult.model_validate(a.result) if a.result and a.kind != AnalysisKind.PROFILE else None,
    )


def find(session: Session, caller: Caller, analysis_id: uuid.UUID, *, with_result: bool = False) -> Analysis:
    options: list[Any] = [*WITH_NAMES] + ([undefer(Analysis.result)] if with_result else [])
    analysis = session.scalar(
        select(Analysis)
        .where(Analysis.id == analysis_id, Analysis.workspace_id == caller.workspace_id)
        .options(*options)
    )
    if analysis is None:
        raise not_found("Analysis")
    return analysis


def list_analyses(
    session: Session,
    caller: Caller,
    *,
    dataset_id: uuid.UUID | None = None,
    contract_id: uuid.UUID | None = None,
    kinds: list[AnalysisKind] | None = None,
    decision: str | None = None,
    status: RunStatus | None = None,
    include_profiles: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> Page[AnalysisSummary]:
    query = select(Analysis).where(Analysis.workspace_id == caller.workspace_id).order_by(Analysis.created_at.desc())
    if dataset_id:
        query = query.join(DatasetVersion, Analysis.dataset_version_id == DatasetVersion.id).where(
            DatasetVersion.dataset_id == dataset_id
        )
    if contract_id:
        query = query.join(ContractVersion, Analysis.contract_version_id == ContractVersion.id).where(
            ContractVersion.contract_id == contract_id
        )
    if kinds:
        query = query.where(Analysis.kind.in_(kinds))
    elif not include_profiles:
        query = query.where(Analysis.kind != AnalysisKind.PROFILE)
    if decision:
        query = query.where(Analysis.decision == decision)
    if status:
        query = query.where(Analysis.status == status)
    items, total = paginate(session, query.options(*WITH_NAMES), limit, offset)
    return Page(items=[summary(a) for a in items], total=total, limit=limit, offset=offset)


def _enqueue(session: Session, caller: Caller, **values: Any) -> Analysis:
    now = utcnow()
    analysis = Analysis(
        workspace_id=caller.workspace_id, created_by=caller.user.id, engine_version=ENGINE_VERSION,
        as_of=now, created_at=now, **values,
    )  # fmt: skip
    session.add(analysis)
    session.flush()
    session.add(Job(analysis_id=analysis.id))
    session.flush()
    return analysis


def request_profile(session: Session, caller: Caller, version: DatasetVersion, target: str | None) -> Analysis:
    config = AnalysisConfig(target_column=target, run_anomalies=False)
    return _enqueue(
        session, caller, kind=AnalysisKind.PROFILE.value, dataset_version_id=version.id,
        config=config.model_dump(mode="json"),
    )  # fmt: skip


def request_analysis(session: Session, caller: Caller, body: AnalysisIn) -> Analysis:
    """Resolve names and defaults to exact versions, then queue the work."""
    if body.dataset_version_id:
        version = find_version(session, caller, body.dataset_version_id)
        dataset = version.dataset
        if body.dataset and find_dataset(session, caller, body.dataset).id != dataset.id:
            raise ApiError(422, "mismatch", "The version does not belong to that dataset.")
    elif body.dataset:
        dataset = find_dataset(session, caller, body.dataset)
        if not dataset.versions:
            raise conflict("The dataset has no versions yet.")
        version = dataset.versions[0]
    else:
        raise ApiError(422, "validation_error", "Name a dataset or a dataset version.")
    if dataset.archived_at:
        raise conflict("The dataset is archived.")
    if body.kind is AnalysisKind.PROFILE:
        return request_profile(
            session, caller, version, body.config.target_column if body.config else dataset.target_column
        )

    config = body.config or AnalysisConfig()
    names = {c["name"] for c in version.ingest["columns"]}
    if config.target_column is None:
        # A version that lost its target column must still be analysed.
        config = config.model_copy(update={"target_column": dataset.target_column})
    elif config.target_column not in names:
        raise ApiError(422, "unknown_column", f"There is no column named '{config.target_column}' in this dataset.")
    config = config.model_copy(update={"run_anomalies": body.kind in (AnalysisKind.FULL, AnalysisKind.ANOMALIES)})

    reference = None
    if body.kind in (AnalysisKind.FULL, AnalysisKind.DRIFT):
        if body.reference_version_id:
            reference = find_version(session, caller, body.reference_version_id)
        elif dataset.baseline_version_id and dataset.baseline_version_id != version.id:
            reference = find_version(session, caller, dataset.baseline_version_id)
        if reference is None and body.kind is AnalysisKind.DRIFT:
            raise ApiError(422, "reference_required", "Choose a reference version, or set a baseline for the dataset.")
        if reference is not None and reference.id == version.id:
            raise ApiError(422, "same_version", "The reference and the current dataset are the same version.")

    contract: Contract | None = None
    if body.kind in (AnalysisKind.FULL, AnalysisKind.VALIDATION):
        if contract_key := body.contract or dataset.contract_id:
            contract = documents.find(session, caller, Contract, contract_key)
        elif body.kind is AnalysisKind.VALIDATION:
            raise ApiError(422, "contract_required", "Choose a contract, or set one for the dataset.")

    if policy_key := body.policy or dataset.policy_id:
        policy = documents.find(session, caller, Policy, policy_key)
    else:
        default = documents.default_policy(session, caller.workspace_id)
        if default is None:
            raise conflict("The workspace has no default policy.")
        policy = default

    analysis = _enqueue(
        session, caller, kind=body.kind.value, dataset_version_id=version.id,
        reference_version_id=reference.id if reference else None,
        contract_version_id=contract.versions[0].id if contract else None,
        policy_version_id=policy.versions[0].id,
        config=config.model_dump(mode="json"),
    )  # fmt: skip
    audit(
        session, caller, "analysis.requested", "analysis", analysis.id,
        f"Requested {body.kind.value} analysis of '{dataset.name}' v{version.number}.",
    )  # fmt: skip
    return analysis


def retry(session: Session, caller: Caller, analysis: Analysis) -> Analysis:
    """Run the same request again as a new analysis. The failed one stays."""
    if analysis.status not in (RunStatus.FAILED, RunStatus.CANCELLED):
        raise conflict("Only failed or cancelled analyses can be retried.")
    copy = _enqueue(
        session, caller, kind=analysis.kind, dataset_version_id=analysis.dataset_version_id,
        reference_version_id=analysis.reference_version_id, contract_version_id=analysis.contract_version_id,
        policy_version_id=analysis.policy_version_id, config=analysis.config,
    )  # fmt: skip
    audit(session, caller, "analysis.retried", "analysis", copy.id, f"Retried analysis {analysis.id}.")
    return copy


def cancel(session: Session, caller: Caller, analysis: Analysis) -> None:
    job = session.scalar(select(Job).where(Job.analysis_id == analysis.id).with_for_update())
    if job is None or job.status not in (RunStatus.QUEUED, RunStatus.RUNNING):
        raise conflict("This analysis has already finished.")
    if job.status == RunStatus.QUEUED:
        job.status = analysis.status = RunStatus.CANCELLED.value
        analysis.completed_at = utcnow()
    else:
        job.cancel_requested = True  # The worker stops it within a few seconds.
    audit(session, caller, "analysis.cancelled", "analysis", analysis.id, f"Cancelled analysis {analysis.id}.")


def _trusted(version: DatasetVersion, reference: DatasetVersion | None) -> DatasetVersion | None:
    """The version whose rows count as right. The baseline has no reference, so it is compared with itself."""
    return reference or (version if version.dataset.baseline_version_id == version.id else None)


def rule_rows(a: Analysis, rule_id: str) -> list[int]:
    """Evaluate one rule again on the stored file, which never changes, to name all of its rows."""
    body = ContractBody.model_validate(a.contract_version.body) if a.contract_version else None
    rule = next((r for r in body.rules if r.id == rule_id), None) if body else None
    if rule is None:
        raise not_found("Rule")
    trusted = _trusted(a.version, a.reference)
    rows = rows_breaking(open_table(a.version), rule, a.as_of, open_table(trusted) if trusted else None)
    return [int(row) for row in rows]


def report_context(a: Analysis) -> ReportContext:
    def name(v: DatasetVersion | None) -> str | None:
        return f"{v.dataset.name} v{v.number} ({v.sha256[:12]})" if v else None

    c, p = a.contract_version, a.policy_version
    return ReportContext(
        analysis_id=str(a.id), dataset=a.version.dataset.name, version=a.version.number,
        content_hash=a.version.sha256, schema_fingerprint=a.version.schema_fingerprint, reference=name(a.reference),
        contract=f"{c.contract.name} v{c.number}" if c else None,
        policy=f"{p.policy.name} v{p.number}" if p else "",
        engine_version=a.engine_version, analysed_at=a.as_of.isoformat(),
    )  # fmt: skip


# ------------------------------------------------------- run by the worker


def execute(session: Session, analysis_id: uuid.UUID) -> None:
    """Compute one analysis and store its result in a single final update."""
    a = session.get_one(Analysis, analysis_id)
    version, reference = a.version, a.reference
    dataset: Dataset = version.dataset
    config = AnalysisConfig.model_validate(a.config)

    def on_stage(stage: str) -> None:
        session.execute(update(Analysis).where(Analysis.id == analysis_id).values(stage=stage))
        session.commit()

    def load(v: DatasetVersion) -> EngineDataset:
        return EngineDataset(open_table(v), IngestResult.model_validate(v.ingest))

    result = run_analysis(
        load(version),
        as_of=a.as_of,
        config=config,
        contract=ContractBody.model_validate(a.contract_version.body) if a.contract_version else None,
        reference=load(reference) if reference else None,
        policy=GatePolicy.model_validate(a.policy_version.body) if a.policy_version else None,
        profile=DatasetProfile.model_validate(version.profile) if version.profile else None,
        trusted=load(trusted) if (trusted := _trusted(version, reference)) else None,
        on_stage=on_stage,
    )
    outdated = (version.profile or {}).get("version", 1) != PROFILE_VERSION
    if outdated or a.kind == AnalysisKind.PROFILE:
        version.profile = result.profile.model_dump(mode="json")
    values: dict[str, Any] = {"status": RunStatus.COMPLETED.value, "stage": None, "completed_at": utcnow()}
    if a.kind == AnalysisKind.PROFILE:
        # A profile describes data. It does not judge it, so it has no decision.
        values["result"] = {"profile": version.profile}
    else:
        values |= {
            "result": result.model_dump(mode="json"),
            "decision": result.decision.status.value,
            "quality_score": result.decision.quality_score,
            "decision_hash": result.decision.decision_hash,
        }
    # Someone else may have ended the run meanwhile: it was cancelled, or another
    # worker took over because this one looked dead. The first result stands.
    stored = session.scalar(
        update(Analysis)
        .where(Analysis.id == analysis_id, Analysis.status == RunStatus.RUNNING)
        .values(**values)
        .returning(Analysis.id)
    )
    if stored is None:
        session.rollback()
        log.warning("analysis had already ended", extra={"analysis_id": str(analysis_id)})
        return
    session.execute(update(Job).where(Job.analysis_id == analysis_id).values(status=RunStatus.COMPLETED.value))
    session.commit()
    log.info("analysis completed", extra={"analysis_id": str(analysis_id), "dataset_id": str(dataset.id)})
