"""Run the analysis stages in order and return one result object."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from pydantic import Field

from .anomaly import AnomalyConfig, AnomalyResult, detect_anomalies
from .contracts.evaluator import ContractResult, evaluate_contract
from .contracts.models import Contract
from .drift import DriftConfig, DriftResult, compare_tables
from .explain import Explanation, explain_all, plain_summary
from .gate import GateDecision, GatePolicy, decide
from .ingestion.service import IngestResult
from .ingestion.table import Table
from .labels import LabelCheck, check_labels
from .profiling import PROFILE_VERSION, DatasetProfile, profile_table
from .scoring import QualityScore, score_quality
from .types import Model

STAGES = ("profile", "validate", "drift", "anomalies", "labels", "gate", "report")


class AnalysisConfig(Model):
    """Everything that can change a result, besides the data itself."""

    target_column: str | None = None
    drift: DriftConfig = Field(default_factory=DriftConfig)
    anomalies: AnomalyConfig = Field(default_factory=AnomalyConfig)
    run_anomalies: bool = True
    #: Look for labels that are probably wrong. Off by default, because it trains models and takes longer.
    check_labels: bool = False


class AnalysisResult(Model):
    ingestion: IngestResult
    profile: DatasetProfile
    validation: ContractResult | None = None
    drift: DriftResult | None = None
    anomalies: AnomalyResult | None = None
    labels: LabelCheck | None = None
    scores: QualityScore
    decision: GateDecision
    explanations: list[Explanation]
    #: What the result means and what to do first, in a few sentences.
    summary: list[str] = []


@dataclass(frozen=True)
class Dataset:
    table: Table
    ingest: IngestResult


def run_analysis(
    current: Dataset,
    *,
    as_of: datetime,
    config: AnalysisConfig | None = None,
    contract: Contract | None = None,
    reference: Dataset | None = None,
    policy: GatePolicy | None = None,
    profile: DatasetProfile | None = None,
    trusted: Dataset | None = None,
    on_stage: Callable[[str], None] = lambda stage: None,
) -> AnalysisResult:
    """``profile`` may be passed when this version was already profiled. ``trusted`` is the version that rows must
    match when it is not the ``reference`` for drift, as for the trusted version itself."""
    config = config or AnalysisConfig()
    policy = policy or GatePolicy()

    on_stage("profile")
    # A label the data does not have is not in the profile either.
    target = config.target_column if current.table.has(config.target_column or "") else None
    if profile is None or profile.version != PROFILE_VERSION or profile.target_column != target:
        profile = profile_table(current.table, config.target_column)

    outcome = None
    if contract is not None:
        on_stage("validate")
        rows = trusted or reference
        outcome = evaluate_contract(current.table, contract, as_of, rows.table if rows else None)

    drift = None
    if reference is not None:
        on_stage("drift")
        drift = compare_tables(reference.table, current.table, config.drift, config.target_column)

    anomalies = None
    if config.run_anomalies:
        on_stage("anomalies")
        anomalies = detect_anomalies(
            current.table,
            config.anomalies,
            exclude=set(profile.potential_identifiers),
            violating_rows=outcome.violating_rows if outcome else None,
        )

    labels = None
    if config.check_labels:
        on_stage("labels")
        labels = check_labels(current.table, target)

    on_stage("gate")
    validation = outcome.result if outcome else None
    scores = score_quality(profile, current.ingest, outcome, drift, policy.weights)
    decision = decide(
        policy, profile=profile, ingest=current.ingest, score=scores,
        contract=validation, drift=drift, anomalies=anomalies, labels=labels,
    )  # fmt: skip

    on_stage("report")
    explanations = explain_all(profile, validation, drift, anomalies, labels)
    return AnalysisResult(
        ingestion=current.ingest,
        profile=profile,
        validation=validation,
        drift=drift,
        anomalies=anomalies,
        labels=labels,
        scores=scores,
        decision=decision,
        explanations=explanations,
        summary=plain_summary(decision, validation, drift, explanations),
    )
