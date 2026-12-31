"""Database tables.

Rows in ``contract_versions``, ``policy_versions`` and ``audit_events`` never
change after insert, and neither does a completed analysis. Triggers created by
the migrations enforce this inside PostgreSQL. The only exception is an erasure
(see ``services/erasure.py``), which removes a dataset with all its analyses.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Role(StrEnum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"

    @property
    def rank(self) -> int:
        return {Role.VIEWER: 0, Role.EDITOR: 1, Role.OWNER: 2}[self]


class AnalysisKind(StrEnum):
    PROFILE = "profile"
    VALIDATION = "validation"
    DRIFT = "drift"
    ANOMALIES = "anomalies"
    FULL = "full"


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


Id = Mapped[uuid.UUID]
Json = Mapped[dict[str, Any]]


def primary_key() -> Any:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def timestamp(**kwargs: Any) -> Any:
    return mapped_column(DateTime(timezone=True), **kwargs)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Id = primary_key()
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = timestamp(default=utcnow)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("uq_users_email", text("lower(email)"), unique=True),)
    id: Id = primary_key()
    workspace_id: Id = mapped_column(ForeignKey("workspaces.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(default=True)
    notifications_read_at: Mapped[datetime | None] = timestamp()
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    workspace: Mapped[Workspace] = relationship()


class LoginSession(Base):
    __tablename__ = "sessions"
    id: Id = primary_key()
    user_id: Id = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    expires_at: Mapped[datetime] = timestamp()
    user: Mapped[User] = relationship()


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Id = primary_key()
    user_id: Id = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Id = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    expires_at: Mapped[datetime | None] = timestamp()
    last_used_at: Mapped[datetime | None] = timestamp()
    revoked_at: Mapped[datetime | None] = timestamp()
    user: Mapped[User] = relationship()


class _Named:
    """Columns shared by datasets, contracts and policies."""

    id: Id = primary_key()
    workspace_id: Id = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    archived_at: Mapped[datetime | None] = timestamp()


def _unique_name(table: str) -> Index:
    """Names are unique among items that are not archived."""
    return Index(
        f"uq_{table}_name",
        "workspace_id",
        text("lower(name)"),
        unique=True,
        postgresql_where=text("archived_at IS NULL"),
    )


class Contract(_Named, Base):
    __tablename__ = "contracts"
    __table_args__ = (_unique_name("contracts"),)
    versions: Mapped[list[ContractVersion]] = relationship(order_by="ContractVersion.number.desc()")


class ContractVersion(Base):
    __tablename__ = "contract_versions"
    __table_args__ = (UniqueConstraint("contract_id", "number"),)
    id: Id = primary_key()
    contract_id: Id = mapped_column(ForeignKey("contracts.id"))
    number: Mapped[int]
    body: Json = mapped_column(JSONB)
    body_hash: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    contract: Mapped[Contract] = relationship(back_populates="versions")


class Policy(_Named, Base):
    __tablename__ = "policies"
    __table_args__ = (
        _unique_name("policies"),
        Index("uq_policies_default", "workspace_id", unique=True, postgresql_where=text("is_default")),
    )
    is_default: Mapped[bool] = mapped_column(default=False)
    versions: Mapped[list[PolicyVersion]] = relationship(order_by="PolicyVersion.number.desc()")


class PolicyVersion(Base):
    __tablename__ = "policy_versions"
    __table_args__ = (UniqueConstraint("policy_id", "number"),)
    id: Id = primary_key()
    policy_id: Id = mapped_column(ForeignKey("policies.id"))
    number: Mapped[int]
    body: Json = mapped_column(JSONB)
    body_hash: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    policy: Mapped[Policy] = relationship(back_populates="versions")


class Dataset(_Named, Base):
    __tablename__ = "datasets"
    __table_args__ = (_unique_name("datasets"),)
    project: Mapped[str] = mapped_column(String(80), default="default")
    #: Used when an analysis does not name its own.
    target_column: Mapped[str | None] = mapped_column(String(300))
    contract_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contracts.id"))
    policy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policies.id"))
    baseline_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dataset_versions.id", use_alter=True, name="fk_datasets_baseline_version_id")
    )
    versions: Mapped[list[DatasetVersion]] = relationship(
        order_by="DatasetVersion.number.desc()", foreign_keys="DatasetVersion.dataset_id"
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "number"), UniqueConstraint("dataset_id", "sha256", "reading_key"))
    id: Id = primary_key()
    dataset_id: Id = mapped_column(ForeignKey("datasets.id"))
    number: Mapped[int]
    parent_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dataset_versions.id"))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    #: Encoding, delimiter and columns kept as text. The same bytes read another way are another version.
    reading_key: Mapped[str] = mapped_column(String(40))
    schema_fingerprint: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    file_format: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    row_count: Mapped[int] = mapped_column(BigInteger)
    column_count: Mapped[int]
    storage_key: Mapped[str] = mapped_column(String(200))
    ingest: Json = mapped_column(JSONB)
    profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    source: Mapped[str] = mapped_column(String(300), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    dataset: Mapped[Dataset] = relationship(back_populates="versions", foreign_keys=[dataset_id])


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("status <> 'completed' OR result IS NOT NULL", name="completed_has_result"),
        Index("ix_analyses_workspace_created", "workspace_id", "created_at"),
    )
    id: Id = primary_key()
    workspace_id: Id = mapped_column(ForeignKey("workspaces.id"))
    kind: Mapped[str] = mapped_column(String(16))
    dataset_version_id: Id = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    reference_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    contract_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("contract_versions.id"))
    policy_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("policy_versions.id"))
    config: Json = mapped_column(JSONB)
    #: The clock freshness rules use, fixed when the analysis is requested.
    as_of: Mapped[datetime] = timestamp()
    engine_version: Mapped[str] = mapped_column(String(20))

    status: Mapped[str] = mapped_column(String(16), default=RunStatus.QUEUED.value)
    stage: Mapped[str | None] = mapped_column(String(20))
    decision: Mapped[str | None] = mapped_column(String(10))
    quality_score: Mapped[float | None]
    decision_hash: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), deferred=True)
    error_code: Mapped[str | None] = mapped_column(String(60))
    error_message: Mapped[str | None] = mapped_column(Text)

    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    started_at: Mapped[datetime | None] = timestamp()
    completed_at: Mapped[datetime | None] = timestamp()

    version: Mapped[DatasetVersion] = relationship(foreign_keys=[dataset_version_id])
    reference: Mapped[DatasetVersion | None] = relationship(foreign_keys=[reference_version_id])
    contract_version: Mapped[ContractVersion | None] = relationship()
    policy_version: Mapped[PolicyVersion | None] = relationship()
    job: Mapped[Job] = relationship(back_populates="analysis", uselist=False)


class Job(Base):
    """Execution state of an analysis. PostgreSQL is the queue's source of truth."""

    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_status_created", "status", "created_at"),)
    id: Id = primary_key()
    analysis_id: Id = mapped_column(ForeignKey("analyses.id"), unique=True)
    status: Mapped[str] = mapped_column(String(16), default=RunStatus.QUEUED.value)
    attempts: Mapped[int] = mapped_column(default=0)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    worker: Mapped[str | None] = mapped_column(String(80))
    heartbeat_at: Mapped[datetime | None] = timestamp()
    created_at: Mapped[datetime] = timestamp(default=utcnow)
    analysis: Mapped[Analysis] = relationship(back_populates="job")


class LineageLink(Base):
    """Something outside DataSentinel that a version came from or went into."""

    __tablename__ = "lineage_links"
    id: Id = primary_key()
    dataset_version_id: Id = mapped_column(ForeignKey("dataset_versions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # source | transformation | experiment | model
    name: Mapped[str] = mapped_column(String(200))
    uri: Mapped[str] = mapped_column(String(500), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = timestamp(default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_events_workspace_created", "workspace_id", "created_at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    workspace_id: Id = mapped_column(ForeignKey("workspaces.id"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    actor: Mapped[str] = mapped_column(String(254))
    action: Mapped[str] = mapped_column(String(60))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(String(400))
    created_at: Mapped[datetime] = timestamp(default=utcnow)
