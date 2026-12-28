"""Typed views of API responses. ``raw`` always holds the complete payload."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Status = Literal["PASS", "WARNING", "BLOCK"]


@dataclass(frozen=True)
class Version:
    id: str
    dataset_id: str
    number: int
    sha256: str
    row_count: int
    column_count: int
    filename: str
    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Version:
        return cls(
            data["id"], data["dataset_id"], data["number"], data["sha256"], data["row_count"], data["column_count"],
            data["filename"], data,
        )  # fmt: skip


@dataclass(frozen=True)
class Dataset:
    id: str
    name: str
    project: str
    #: healthy, attention, blocked or not_evaluated
    status: str
    quality_score: float | None
    version_count: int
    latest_version: Version | None
    raw: dict[str, Any] = field(repr=False)
    #: After an upload: the version it produced, and whether the file was already known.
    uploaded_version: Version | None = None
    deduplicated: bool = False

    @classmethod
    def from_api(cls, data: dict[str, Any], upload: dict[str, Any] | None = None) -> Dataset:
        latest = data.get("latest_version")
        return cls(
            id=data["id"], name=data["name"], project=data["project"], status=data["status"],
            quality_score=data["quality_score"], version_count=data["version_count"],
            latest_version=Version.from_api(latest) if latest else None, raw=data,
            uploaded_version=Version.from_api(upload["version"]) if upload else None,
            deduplicated=bool(upload and upload["deduplicated"]),
        )  # fmt: skip


@dataclass(frozen=True)
class Profile:
    version_id: str
    row_count: int
    column_count: int
    missing_fraction: float
    duplicate_rows: int
    columns: dict[str, dict[str, Any]] = field(repr=False)
    observations: list[str] = field(repr=False)
    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Profile:
        p = data["profile"]
        return cls(
            data["version_id"], p["row_count"], p["column_count"], p["missing_fraction"], p["duplicate_rows"],
            {c["name"]: c for c in p["columns"]}, [o["message"] for o in p["observations"]], p,
        )  # fmt: skip


@dataclass(frozen=True)
class Finding:
    check: str
    message: str
    severity: str
    evidence: str


@dataclass(frozen=True)
class Decision:
    """The outcome of the quality gate."""

    status: Status
    quality_score: float | None
    summary: str
    blocking: list[Finding]
    warnings: list[Finding]
    passed: list[Finding] = field(repr=False)
    analysis_id: str
    decision_hash: str
    raw: dict[str, Any] = field(repr=False)
    ignored: list[Finding] = field(default_factory=list, repr=False)
    #: What the decision means and what to do first, in a few sentences.
    in_plain_words: list[str] = field(default_factory=list, repr=False)

    @property
    def ok(self) -> bool:
        """True unless the gate blocks the dataset."""
        return self.status != "BLOCK"

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Decision:
        d = data["decision"]

        def findings(name: str) -> list[Finding]:
            return [Finding(**item) for item in d[name]]

        return cls(
            d["status"], d["quality_score"], d["summary"], findings("blocking"), findings("warnings"),
            findings("passed"), data["analysis_id"], d["decision_hash"], data, findings("ignored"),
            data.get("in_plain_words", []),
        )  # fmt: skip


@dataclass(frozen=True)
class Analysis:
    id: str
    kind: str
    #: queued, running, completed, failed or cancelled
    status: str
    decision: Status | None
    quality_score: float | None
    result: dict[str, Any] | None = field(repr=False)
    raw: dict[str, Any] = field(repr=False)

    @property
    def failed_rules(self) -> list[dict[str, Any]]:
        validation = (self.result or {}).get("validation") or {}
        return [r for r in validation.get("results", []) if r["status"] == "fail"]

    @property
    def drifted_features(self) -> list[str]:
        drift = (self.result or {}).get("drift") or {}
        return [*drift.get("significant_features", []), *drift.get("potential_features", [])]

    @property
    def changed_relationships(self) -> list[dict[str, Any]]:
        """Pairs of columns that no longer go together as in the reference."""
        drift = (self.result or {}).get("drift") or {}
        return list(drift.get("relationships", []))

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Analysis:
        return cls(
            data["id"], data["kind"], data["status"], data["decision"], data["quality_score"], data.get("result"), data
        )


@dataclass(frozen=True)
class CleaningPlan:
    #: Each with title, column, affected and active. Inactive steps are suggestions inside comments.
    steps: list[dict[str, Any]]
    script: str = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> CleaningPlan:
        return cls(data["steps"], data["script"])


@dataclass(frozen=True)
class Contract:
    id: str
    name: str
    version: int
    rules: list[dict[str, Any]] = field(repr=False)
    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Contract:
        return cls(data["id"], data["name"], data["latest"]["number"], data["latest"]["body"]["rules"], data)


@dataclass(frozen=True)
class Policy:
    id: str
    name: str
    version: int
    is_default: bool
    body: dict[str, Any] = field(repr=False)
    raw: dict[str, Any] = field(repr=False)

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> Policy:
        return cls(data["id"], data["name"], data["latest"]["number"], data["is_default"], data["latest"]["body"], data)
