"""Quality gate: apply a policy to the evidence and decide PASS, WARNING or BLOCK."""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from .anomaly import AnomalyResult
from .contracts.evaluator import ContractResult
from .drift.detector import DriftClass, DriftResult
from .ingestion.service import IngestResult
from .labels import LabelCheck
from .profiling import DatasetProfile
from .scoring import DIMENSIONS, QualityScore, ScoringWeights
from .types import Model, Severity

Action = Literal["ignore", "warn", "block"]


class GateStatus(StrEnum):
    PASS = "PASS"  # noqa: S105
    WARNING = "WARNING"
    BLOCK = "BLOCK"


DEFAULT_SEVERITY_ACTIONS: dict[Severity, Action] = {
    Severity.CRITICAL: "block",
    Severity.HIGH: "warn",
    Severity.MEDIUM: "warn",
    Severity.LOW: "ignore",
    Severity.INFORMATIONAL: "ignore",
}


class GatePolicy(Model):
    """What blocks a release, what only warns, and what is ignored."""

    min_score_block: float = Field(default=60, ge=0, le=100, description="Block below this overall score.")
    min_score_warn: float = Field(default=85, ge=0, le=100, description="Warn below this overall score.")
    dimension_minimums: dict[str, float] = Field(
        default_factory=dict, description="Block when a dimension scores below its minimum."
    )
    severity_actions: dict[Severity, Action] = Field(
        default_factory=lambda: dict(DEFAULT_SEVERITY_ACTIONS),
        description="What a failed contract rule of each severity does.",
    )
    no_contract: Action = "warn"
    no_reference: Action = "ignore"
    significant_drift: Action = "warn"
    potential_drift: Action = "warn"
    label_shift: Action = "warn"
    missingness_drift: Action = "warn"
    schema_change: Action = "warn"
    relationship_drift: Action = Field(default="warn", description="Two columns no longer go together as before.")
    suspicious_values: Action = Field(
        default="warn", description="Placeholders such as -999 or '?', and infinite values, stored as data."
    )
    possible_leakage: Action = Field(default="warn", description="A column gives the label away.")
    suspect_labels: Action = Field(default="warn", description="Labels that the rest of the data speaks against.")
    max_suspect_label_fraction: float = Field(default=0.0, ge=0, le=1)
    insufficient_evidence: Action = "warn"
    max_significant_share: float | None = Field(
        default=None, ge=0, le=1, description="Block when more than this share of features drifts significantly."
    )
    ingestion_issues: Action = "warn"
    duplicate_rows: Action = "warn"
    max_duplicate_fraction: float = Field(default=0.01, ge=0, le=1)
    anomalies: Action = "ignore"
    max_anomalous_fraction: float = Field(default=0.05, ge=0, le=1)
    weights: ScoringWeights = Field(default_factory=ScoringWeights)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.min_score_block > self.min_score_warn:
            raise ValueError("The blocking score must not be above the warning score.")
        unknown = set(self.dimension_minimums) - set(DIMENSIONS)
        if unknown:
            raise ValueError(f"Unknown dimension: {', '.join(sorted(unknown))}.")
        if any(not 0 <= v <= 100 for v in self.dimension_minimums.values()):
            raise ValueError("Dimension minimums must be between 0 and 100.")
        for severity in Severity:
            self.severity_actions.setdefault(severity, DEFAULT_SEVERITY_ACTIONS[severity])
        return self


class Finding(Model):
    check: str
    message: str
    severity: Severity
    #: Path into the analysis result where the evidence is stored.
    evidence: str


class GateDecision(Model):
    status: GateStatus
    quality_score: float | None
    score_coverage: float
    blocking: list[Finding]
    warnings: list[Finding]
    ignored: list[Finding]
    passed: list[Finding]
    summary: str
    #: SHA-256 of the evidence and the policy, without identifiers or times.
    decision_hash: str


class _Collector:
    def __init__(self) -> None:
        self.found: dict[str, list[Finding]] = {"block": [], "warn": [], "ignore": [], "pass": []}

    def add(self, action: str, check: str, message: str, severity: Severity, evidence: str) -> None:
        self.found[action].append(Finding(check=check, message=message, severity=severity, evidence=evidence))

    def ok(self, check: str, message: str, evidence: str) -> None:
        self.add("pass", check, message, Severity.INFORMATIONAL, evidence)


def _check_score(out: _Collector, policy: GatePolicy, score: QualityScore) -> None:
    value = score.overall
    if value is None:
        out.add("warn", "quality_score", "No quality score could be computed.", Severity.HIGH, "scores.overall")
    elif value < policy.min_score_block:
        out.add(
            "block", "quality_score",
            f"Quality score {value:.1f} is below the blocking minimum of {policy.min_score_block:g}.",
            Severity.CRITICAL, "scores.overall",
        )  # fmt: skip
    elif value < policy.min_score_warn:
        out.add(
            "warn", "quality_score",
            f"Quality score {value:.1f} is below the target of {policy.min_score_warn:g}.",
            Severity.MEDIUM, "scores.overall",
        )  # fmt: skip
    else:
        out.ok(
            "quality_score",
            f"Quality score {value:.1f} meets the target of {policy.min_score_warn:g}.",
            "scores.overall",
        )
    for d in score.dimensions:
        minimum = policy.dimension_minimums.get(d.name)
        if minimum is None:
            continue
        path, label = f"scores.dimensions.{d.name}", d.name.replace("_", " ")
        if d.score is None:
            out.add(
                "warn",
                f"dimension.{d.name}",
                f"The policy needs a {label} score but there is no evidence for it.",
                Severity.MEDIUM,
                path,
            )
        elif d.score < minimum:
            out.add(
                "block",
                f"dimension.{d.name}",
                f"The {label} score {d.score:.1f} is below its minimum of {minimum:g}.",
                Severity.CRITICAL,
                path,
            )
        else:
            out.ok(f"dimension.{d.name}", f"The {label} score {d.score:.1f} meets its minimum of {minimum:g}.", path)


def _check_contract(out: _Collector, policy: GatePolicy, contract: ContractResult | None) -> None:
    if contract is None:
        out.add(
            policy.no_contract,
            "contract",
            "No contract was applied, so validity is largely unverified.",
            Severity.MEDIUM,
            "validation",
        )
        return
    for r in contract.results:
        path = f"validation.results.{r.rule_id}"
        if r.status == "pass":
            out.ok(f"contract.{r.rule_id}", r.description, path)
        else:
            out.add(
                policy.severity_actions[r.severity],
                f"contract.{r.rule_id}",
                f"{r.description}: {r.actual}",
                r.severity,
                path,
            )


def _check_drift(out: _Collector, policy: GatePolicy, drift: DriftResult | None) -> None:
    if drift is None:
        out.add(policy.no_reference, "drift", "No reference dataset was compared.", Severity.LOW, "drift")
        return
    for change in drift.schema_changes:
        if change.severity in (Severity.HIGH, Severity.MEDIUM):
            out.add(
                policy.schema_change, f"schema.{change.kind}", change.message, change.severity, "drift.schema_changes"
            )
        else:
            out.add("ignore", f"schema.{change.kind}", change.message, change.severity, "drift.schema_changes")
    if not drift.schema_changes:
        out.ok("schema", "The schema matches the reference.", "drift.schema_changes")
    for f in drift.features:
        path = f"drift.features.{f.feature}"
        effect = f" ({f.effect})" if f.effect else ""
        if f.classification is DriftClass.INSUFFICIENT:
            out.add(
                policy.insufficient_evidence,
                f"drift.{f.feature}",
                f"'{f.feature}' could not be checked for drift: {f.reasons[0]}",
                Severity.LOW,
                path,
            )
        elif f.classification is DriftClass.NONE:
            out.ok(f"drift.{f.feature}", f"No significant drift in '{f.feature}'{effect}.", path)
        elif f.role == "label":
            out.add(
                policy.label_shift,
                f"label.{f.feature}",
                f"The label '{f.feature}' shows {f.classification.value.replace('_', ' ')}{effect}.",
                f.severity,
                path,
            )
        else:
            action = policy.significant_drift if f.classification is DriftClass.SIGNIFICANT else policy.potential_drift
            out.add(
                action,
                f"drift.{f.feature}",
                f"'{f.feature}' shows {f.classification.value.replace('_', ' ')}{effect}.",
                f.severity,
                path,
            )
    for name, missing in drift.missingness_by_column():
        if missing.classification is not DriftClass.NONE:
            out.add(
                policy.missingness_drift,
                f"missingness.{name}",
                f"Missing values in '{name}' went from {missing.reference_fraction:.1%} to "
                f"{missing.current_fraction:.1%}{missing.note}.",
                Severity.HIGH if missing.classification is DriftClass.SIGNIFICANT else Severity.MEDIUM,
                f"drift.missingness.{name}",
            )
    for r in drift.relationships:
        out.add(
            policy.relationship_drift,
            f"relationship.{r.a}.{r.b}",
            f"{r.pair} no longer go together as before: correlation {r.reference:+.2f}, now {r.current:+.2f}.",
            r.severity,
            f"drift.relationships.{r.a}.{r.b}",
        )
    if drift.compared_relationships and not drift.relationships:
        out.ok(
            "relationships",
            f"All {drift.compared_relationships:,} pairs of columns go together as in the reference.",
            "drift.relationships",
        )
    if policy.max_significant_share is not None:
        evaluated = drift.compared_features - len(drift.insufficient_features)
        share = len(drift.significant_features) / evaluated if evaluated else 0.0
        message = f"{share:.0%} of features drift significantly; the policy allows {policy.max_significant_share:.0%}."
        if share > policy.max_significant_share:
            out.add("block", "drift.share", message, Severity.CRITICAL, "drift.significant_features")
        else:
            out.ok("drift.share", message, "drift.significant_features")


def _check_data(
    out: _Collector, policy: GatePolicy, profile: DatasetProfile, ingest: IngestResult, anomalies: AnomalyResult | None
) -> None:
    serious = [i for i in ingest.issues if i.severity in (Severity.CRITICAL, Severity.HIGH, Severity.MEDIUM)]
    for issue in serious:
        name = f"ingestion.{issue.code}" + (f".{issue.column}" if issue.column else "")
        out.add(policy.ingestion_issues, name, issue.message, issue.severity, "ingestion.issues")
    if not serious:
        out.ok("ingestion", "The file was read without problems.", "ingestion.issues")
    message = f"{profile.duplicate_rows:,} duplicated rows ({profile.duplicate_fraction:.2%})."
    if profile.duplicate_fraction > policy.max_duplicate_fraction:
        out.add(policy.duplicate_rows, "duplicates", message, Severity.MEDIUM, "profile.duplicate_rows")
    else:
        out.ok("duplicates", message, "profile.duplicate_rows")
    empty = [c.name for c in profile.columns if c.missing_count == c.count]
    if empty:
        out.add(
            "warn",
            "empty_columns",
            f"Columns without any value: {', '.join(empty[:10])}.",
            Severity.HIGH,
            "profile.columns",
        )
    suspicious = False
    for c in profile.columns:
        certain = [p for p in c.placeholders if p.certain]
        if certain:
            suspicious = True
            listed = ", ".join(f"'{p.value}' ({p.count:,} times)" for p in certain[:3])
            out.add(
                policy.suspicious_values,
                f"placeholders.{c.name}",
                f"'{c.name}' uses {listed} in place of missing values.",
                Severity.HIGH if c.hidden_missing >= 0.05 * c.count else Severity.MEDIUM,
                f"profile.columns.{c.name}.placeholders",
            )
        if c.numeric and c.numeric.infinite:
            suspicious = True
            out.add(
                policy.suspicious_values,
                f"infinite.{c.name}",
                f"'{c.name}' has {c.numeric.infinite:,} infinite values.",
                Severity.HIGH,
                f"profile.columns.{c.name}.numeric.infinite",
            )
    if not suspicious:
        out.ok("suspicious_values", "No placeholders or infinite values are stored as data.", "profile.columns")
    for hint in profile.leakage:
        out.add(policy.possible_leakage, f"leakage.{hint.column}", hint.message, Severity.HIGH, "profile.leakage")
    if anomalies is not None:
        message = f"{anomalies.anomalous_rows:,} unusual rows ({anomalies.anomalous_fraction:.2%})."
        if anomalies.anomalous_fraction > policy.max_anomalous_fraction:
            out.add(policy.anomalies, "anomalies", message, Severity.MEDIUM, "anomalies")
        else:
            out.ok("anomalies", message, "anomalies")


def _check_labels(out: _Collector, policy: GatePolicy, labels: LabelCheck | None) -> None:
    if labels is None:
        return  # nobody asked
    if labels.status == "not_checked":
        out.add(
            "ignore",
            "labels",
            f"The labels in '{labels.column}' could not be checked. {labels.reason}",
            Severity.LOW,
            "labels",
        )
        return
    if labels.reliability == "none":
        out.add("ignore", "labels", labels.reason, Severity.LOW, "labels.self_test")
        return
    count = f"{labels.suspects:,} of {labels.checked:,} labels in '{labels.column}'"
    if labels.reliability == "hint":
        message = f"{count} look odd. In this data only about half of such hints are right, so they are for review."
        out.add("ignore", "labels", message, Severity.LOW, "labels.listed")
    elif labels.suspects and labels.share > policy.max_suspect_label_fraction:
        message = f"{count} are probably wrong ({labels.share:.2%})."
        out.add(policy.suspect_labels, "labels", message, Severity.MEDIUM, "labels.listed")
    else:
        found = labels.self_test.found if labels.self_test else 0.0
        message = f"{count} are probably wrong. The check notices about {found:.0%} of swapped labels in this data."
        out.ok("labels", message, "labels")


def canonical_hash(payload: Any) -> str:
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def decide(
    policy: GatePolicy,
    *,
    profile: DatasetProfile,
    ingest: IngestResult,
    score: QualityScore,
    contract: ContractResult | None = None,
    drift: DriftResult | None = None,
    anomalies: AnomalyResult | None = None,
    labels: LabelCheck | None = None,
) -> GateDecision:
    """Pure function: the same evidence and policy always give the same decision."""
    out = _Collector()
    _check_score(out, policy, score)
    _check_contract(out, policy, contract)
    _check_drift(out, policy, drift)
    _check_data(out, policy, profile, ingest, anomalies)
    _check_labels(out, policy, labels)
    blocking, warnings = out.found["block"], out.found["warn"]
    for group in out.found.values():
        group.sort(key=lambda f: (f.severity.rank, f.check))
    if blocking:
        status = GateStatus.BLOCK
        summary = f"Blocked by {len(blocking)} polic{'y violation' if len(blocking) == 1 else 'y violations'}."
    elif warnings:
        status = GateStatus.WARNING
        summary = f"{len(warnings)} issue{'' if len(warnings) == 1 else 's'} to review; nothing blocks the release."
    else:
        status = GateStatus.PASS
        summary = "Every configured release condition is met."
    findings = {name: [f.model_dump(mode="json") for f in group] for name, group in out.found.items()}
    return GateDecision(
        status=status,
        quality_score=score.overall,
        score_coverage=score.coverage,
        blocking=blocking,
        warnings=warnings,
        ignored=out.found["ignore"],
        passed=out.found["pass"],
        summary=summary,
        decision_hash=canonical_hash(
            {
                "status": status.value,
                "policy": policy.model_dump(mode="json"),
                "score": score.model_dump(mode="json"),
                "findings": findings,
            }
        ),
    )
