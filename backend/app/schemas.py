"""Request and response bodies of the public API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from datasentinel_engine.contracts import Contract
from datasentinel_engine.contracts.models import Rule
from datasentinel_engine.gate import GatePolicy
from datasentinel_engine.ingestion.service import IngestResult
from datasentinel_engine.pipeline import AnalysisConfig, AnalysisResult
from datasentinel_engine.profiling import DatasetProfile
from datasentinel_engine.types import LogicalType

from .models import AnalysisKind, Role, RunStatus


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _email(value: str) -> str:
    local, at, domain = value.partition("@")
    if not (local and at and "." in domain.strip(".")) or " " in value or "@" in domain:
        raise ValueError("Enter a valid e-mail address.")
    return value


Email = Annotated[str, StringConstraints(strip_whitespace=True, max_length=254), AfterValidator(_email)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, Any]] | None = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# ---- accounts


class RegisterIn(In):
    email: Email
    name: Name
    password: Password
    workspace: Name = "My workspace"


class LoginIn(In):
    email: str
    password: str


class UserOut(Out):
    id: uuid.UUID
    email: str
    name: str
    role: Role
    active: bool
    created_at: datetime


class WorkspaceOut(Out):
    id: uuid.UUID
    name: str
    created_at: datetime


class MeOut(BaseModel):
    user: UserOut
    workspace: WorkspaceOut
    #: The role this request runs with. Lower than the user's for a limited key.
    effective_role: Role


class ProfileUpdate(In):
    name: Name


class PasswordChange(In):
    current_password: str
    new_password: Password


class WorkspaceUpdate(In):
    name: Name


class MemberIn(In):
    email: Email
    name: Name
    role: Role
    password: Password


class MemberUpdate(In):
    role: Role | None = None
    active: bool | None = None


class ApiKeyIn(In):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    role: Role = Role.EDITOR
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class ApiKeyOut(Out):
    id: uuid.UUID
    name: str
    prefix: str
    role: Role
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="The full key. It is shown only once.")


# ---- datasets

DatasetStatus = Literal["healthy", "attention", "blocked", "not_evaluated"]


class VersionSummary(Out):
    id: uuid.UUID
    dataset_id: uuid.UUID
    number: int
    parent_version_id: uuid.UUID | None
    sha256: str
    schema_fingerprint: str
    filename: str
    file_format: str
    size_bytes: int
    row_count: int
    column_count: int
    source: str
    note: str
    created_at: datetime


class VersionOut(VersionSummary):
    ingest: IngestResult
    profiled: bool


class DatasetOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    project: str
    target_column: str | None
    contract_id: uuid.UUID | None
    policy_id: uuid.UUID | None
    baseline_version_id: uuid.UUID | None
    created_at: datetime
    archived_at: datetime | None
    version_count: int
    latest_version: VersionSummary | None
    status: DatasetStatus
    quality_score: float | None
    last_analysis_id: uuid.UUID | None
    last_analyzed_at: datetime | None


class UploadOut(BaseModel):
    dataset: DatasetOut
    version: VersionOut
    #: True when this exact file was already stored; no new version is made.
    deduplicated: bool
    profile_analysis_id: uuid.UUID | None


class DatasetUpdate(In):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)
    project: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    target_column: str | None = None
    contract_id: uuid.UUID | None = None
    policy_id: uuid.UUID | None = None
    baseline_version_id: uuid.UUID | None = None


class ErasureIn(In):
    confirm: str = Field(max_length=200, description="The dataset's name, typed again.")


class ErasurePreview(BaseModel):
    """What erasing a dataset removes for good."""

    name: str
    versions: int
    size_bytes: int
    analyses: int
    #: Analyses of other datasets that were compared with a version of this one.
    analyses_of_other_datasets: int


class HistoryPoint(BaseModel):
    version_id: uuid.UUID
    number: int
    created_at: datetime
    row_count: int
    column_count: int
    missing_fraction: float | None
    duplicate_fraction: float | None
    #: From the newest full analysis of the version, if there is one.
    analysis_id: uuid.UUID | None
    decision: Literal["PASS", "WARNING", "BLOCK"] | None
    quality_score: float | None
    drift: str | None
    dimensions: dict[str, float | None]


class ColumnPoint(BaseModel):
    number: int
    logical_type: LogicalType
    missing_fraction: float
    unique_count: int
    placeholders: int
    median: float | None
    #: 5th and 95th percentile.
    low: float | None
    high: float | None
    top_value: str | None
    top_fraction: float | None


class HistoryOut(BaseModel):
    dataset_id: uuid.UUID
    points: list[HistoryPoint]
    columns: list[str]
    column: str | None
    series: list[ColumnPoint]


class PreviewOut(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    offset: int
    total_rows: int


class ProfileOut(BaseModel):
    version_id: uuid.UUID
    profile: DatasetProfile


# ---- contracts and policies


class ContractIn(In):
    name: Name
    description: str = Field(default="", max_length=2000)
    body: Contract
    note: str = Field(default="", max_length=300)


class ContractVersionIn(In):
    body: Contract
    note: str = Field(default="", max_length=300)


class RuleIn(In):
    rule: Rule
    note: str = Field(default="", max_length=300)


class PolicyIn(In):
    name: Name
    description: str = Field(default="", max_length=2000)
    body: GatePolicy = Field(default_factory=GatePolicy)
    note: str = Field(default="", max_length=300)
    is_default: bool = False


class PolicyVersionIn(In):
    body: GatePolicy
    note: str = Field(default="", max_length=300)


class NamedUpdate(In):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=2000)


class ContractVersionOut(Out):
    id: uuid.UUID
    number: int
    body: Contract
    body_hash: str
    note: str
    created_at: datetime


class ContractOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    archived_at: datetime | None
    version_count: int
    latest: ContractVersionOut


class PolicyVersionOut(Out):
    id: uuid.UUID
    number: int
    body: GatePolicy
    body_hash: str
    note: str
    created_at: datetime


class PolicyOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    is_default: bool
    created_at: datetime
    archived_at: datetime | None
    version_count: int
    latest: PolicyVersionOut


# ---- analyses


class AnalysisIn(In):
    """Names or ids are accepted for datasets, contracts and policies.

    Anything left out falls back to the dataset's own release settings.
    """

    kind: AnalysisKind = AnalysisKind.FULL
    dataset: str | None = Field(default=None, description="Dataset id or name. Its latest version is used.")
    dataset_version_id: uuid.UUID | None = None
    reference_version_id: uuid.UUID | None = None
    contract: str | None = Field(default=None, description="Contract id or name.")
    policy: str | None = Field(default=None, description="Policy id or name.")
    config: AnalysisConfig | None = None


class VersionRef(BaseModel):
    dataset_id: uuid.UUID
    dataset_name: str
    version_id: uuid.UUID
    number: int
    sha256: str


class DocumentRef(BaseModel):
    id: uuid.UUID
    name: str
    version_id: uuid.UUID
    number: int


class AnalysisSummary(BaseModel):
    id: uuid.UUID
    kind: AnalysisKind
    status: RunStatus
    stage: str | None
    attempts: int
    dataset: VersionRef
    reference: VersionRef | None
    contract: DocumentRef | None
    policy: DocumentRef | None
    decision: Literal["PASS", "WARNING", "BLOCK"] | None
    quality_score: float | None
    decision_hash: str | None
    error_code: str | None
    error_message: str | None
    engine_version: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class AnalysisOut(AnalysisSummary):
    config: AnalysisConfig
    as_of: datetime
    result: AnalysisResult | None


# ---- lineage, overview and the rest


class RuleRowsOut(BaseModel):
    """Every row that breaks one contract rule. The result itself keeps only the first few."""

    analysis_id: uuid.UUID
    rule_id: str
    #: 1 is the first data row.
    rows: list[int]
    total: int
    limit: int
    offset: int


class LinkIn(In):
    kind: Literal["source", "transformation", "experiment", "model"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    uri: str = Field(default="", max_length=500)
    note: str = Field(default="", max_length=2000)


class LinkOut(Out):
    id: uuid.UUID
    dataset_version_id: uuid.UUID
    kind: str
    name: str
    uri: str
    note: str
    created_at: datetime


class LineageNode(BaseModel):
    id: str
    type: Literal["source", "version", "analysis", "transformation", "experiment", "model"]
    label: str
    detail: str
    status: str | None = None
    created_at: datetime
    data: dict[str, Any] = {}


class LineageEdge(BaseModel):
    source: str
    target: str
    relation: str


class LineageOut(BaseModel):
    dataset_id: uuid.UUID
    nodes: list[LineageNode]
    edges: list[LineageEdge]


class AuditOut(Out):
    id: int
    actor: str
    action: str
    object_type: str
    object_id: str | None
    summary: str
    created_at: datetime


class SearchHit(BaseModel):
    type: Literal["dataset", "contract", "policy", "analysis"]
    id: uuid.UUID
    title: str
    subtitle: str


class NotificationOut(BaseModel):
    analysis_id: uuid.UUID
    title: str
    message: str
    level: Literal["warning", "block", "failed"]
    unread: bool
    created_at: datetime


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class Counted(BaseModel):
    total: int
    new_in_range: int


class TrendPoint(BaseModel):
    analysis_id: uuid.UUID
    dataset_name: str
    version: int
    quality_score: float
    decision: str
    completed_at: datetime


class LatestQuality(BaseModel):
    analysis: AnalysisSummary
    scores: dict[str, Any]


class LatestDrift(BaseModel):
    analysis: AnalysisSummary
    classification: str
    compared: int
    drifted: int
    relations_changed: int
    max_psi: float | None
    max_ks: float | None
    top_feature: dict[str, Any] | None


class QueueState(BaseModel):
    queued: int
    running: int
    failed_in_range: int
    last_heartbeat: datetime | None


class SetupOut(BaseModel):
    """Which first steps the workspace has done."""

    dataset: bool
    contract: bool
    baseline: bool
    analysis: bool
    api_key: bool


class OverviewOut(BaseModel):
    days: int
    datasets: Counted
    versions: Counted
    analyses: Counted
    healthy: int
    attention: int
    blocked: int
    not_evaluated: int
    score_buckets: list[dict[str, Any]]
    latest_quality: LatestQuality | None
    latest_drift: LatestDrift | None
    drift_alerts: list[AnalysisSummary]
    recent: list[AnalysisSummary]
    trend: list[TrendPoint]
    activity: list[AuditOut]
    queue: QueueState
    setup: SetupOut
