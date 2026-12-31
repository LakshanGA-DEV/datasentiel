"""Quality score: six dimensions from 0 to 100 and their weighted mean.

A dimension without evidence is ``None``, never 100. Its weight is spread over
the others and the missing coverage is shown next to the score.
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator

from .contracts.evaluator import ContractOutcome
from .drift.detector import DriftClass, DriftResult
from .ingestion.service import IngestResult
from .profiling import DatasetProfile
from .types import Model, Severity

DIMENSIONS = (
    "completeness",
    "validity",
    "uniqueness",
    "consistency",
    "schema_compliance",
    "statistical_stability",
)


class ScoringWeights(Model):
    completeness: float = Field(default=0.20, ge=0)
    validity: float = Field(default=0.25, ge=0)
    uniqueness: float = Field(default=0.10, ge=0)
    consistency: float = Field(default=0.10, ge=0)
    schema_compliance: float = Field(default=0.20, ge=0)
    statistical_stability: float = Field(default=0.15, ge=0)

    @model_validator(mode="after")
    def _some_weight(self) -> Self:
        if sum(getattr(self, name) for name in DIMENSIONS) <= 0:
            raise ValueError("At least one weight must be above zero.")
        return self


class DimensionScore(Model):
    name: str
    score: float | None
    weight: float
    #: Weight after spreading the weight of dimensions without evidence.
    effective_weight: float
    #: Points this dimension adds to the overall score.
    contribution: float
    formula: str
    details: list[str]


class QualityScore(Model):
    overall: float | None
    #: Share of the total weight that had evidence behind it.
    coverage: float
    dimensions: list[DimensionScore]
    critical_violations: int
    #: Set when a critical violation exists, whatever the score is.
    warning: str | None


def _completeness(profile: DatasetProfile) -> tuple[float | None, str, list[str]]:
    if not profile.columns:
        return None, "", []
    worst = sorted(profile.columns, key=lambda c: -c.missing_fraction)[:3]
    details = [f"'{c.name}' is {c.missing_fraction:.1%} missing." for c in worst if c.missing_count]
    # -999 in place of a value is a missing value that nobody declared.
    hidden = {c.name: c.hidden_missing for c in profile.columns if c.hidden_missing}
    details += [f"'{name}' has {count:,} placeholders, counted as missing." for name, count in list(hidden.items())[:3]]
    cells = profile.row_count * profile.column_count
    return (
        100 * (1 - (profile.missing_cells + sum(hidden.values())) / cells) if cells else None,
        "100 × (1 − (missing cells + placeholders) ÷ all cells)",
        details or ["No missing values."],
    )


def _validity(profile: DatasetProfile, contract: ContractOutcome | None) -> tuple[float | None, str, list[str]]:
    formula = "100 × (1 − failed value checks ÷ all value checks)"
    checks = dict(contract.value_checks) if contract else {}
    typed = {r.column for r in contract.result.results if r.rule_type == "column_type"} if contract else set()
    for c in profile.columns:
        # Type readability is always known, contract or not.
        infinite = c.numeric.infinite if c.numeric else 0
        if c.logical_type.is_numeric or c.logical_type.value == "datetime":
            if c.name in typed and c.invalid_count:
                continue  # The contract's type rule already counted these.
            checks[f"readable:{c.name}"] = (c.count - c.missing_count, c.invalid_count + infinite)
    total = sum(checked for checked, _ in checks.values())
    failed = sum(bad for _, bad in checks.values())
    if total == 0:
        return None, formula, ["No values were checked."]
    details = [f"{failed:,} of {total:,} value checks failed."]
    if not contract:
        details.append("No contract was applied, so only type readability was checked.")
    return 100 * (1 - failed / total), formula, details


def _uniqueness(profile: DatasetProfile, contract: ContractOutcome | None) -> tuple[float | None, str, list[str]]:
    worst, details = profile.duplicate_fraction, []
    details.append(f"{profile.duplicate_rows:,} fully duplicated rows ({profile.duplicate_fraction:.1%}).")
    for r in contract.result.results if contract else []:
        if r.rule_type in ("unique", "primary_key") and r.checked:
            worst = max(worst, r.violation_fraction)
            if r.violations:
                details.append(f"{r.description}: {r.actual}")
    return 100 * (1 - worst), "100 × (1 − worst duplicate share among rows and declared keys)", details


def _consistency(profile: DatasetProfile, ingest: IngestResult) -> tuple[float | None, str, list[str]]:
    formula = "100 × (1 − malformed row share) × (1 − share of text values with variant spelling)"
    values = variants = 0
    details = []
    for c in profile.columns:
        if c.categorical:
            values += c.count - c.missing_count
            variants += c.categorical.inconsistent_count
            if c.categorical.inconsistent_count:
                details.append(
                    f"'{c.name}' has {c.categorical.inconsistent_count:,} values with variant case or spacing."
                )
    total = ingest.row_count + ingest.malformed_rows
    malformed = ingest.malformed_rows / total if total else 0.0
    if ingest.malformed_rows:
        details.append(f"{ingest.malformed_rows:,} malformed rows ({malformed:.2%}).")
    share = variants / values if values else 0.0
    return 100 * (1 - malformed) * (1 - share), formula, details or ["No inconsistencies found."]


def _schema(contract: ContractOutcome | None, drift: DriftResult | None) -> tuple[float | None, str, list[str]]:
    kinds = ("required_column", "column_type", "no_extra_columns")
    rules = [r for r in contract.result.results if r.rule_type in kinds] if contract else []
    if rules:
        failed = [r for r in rules if r.status == "fail"]
        return (
            100 * (1 - len(failed) / len(rules)),
            "100 × passed schema rules ÷ all schema rules",
            [f"{r.description}: {r.actual}" for r in failed[:5]] or [f"All {len(rules)} schema rules pass."],
        )
    if drift:
        broken = [c for c in drift.schema_changes if c.severity in (Severity.HIGH, Severity.MEDIUM)]
        columns = drift.compared_features + len(drift.not_compared) + (1 if drift.label_shift else 0)
        columns += sum(c.kind in ("added", "removed") for c in broken)
        return (
            100 * max(0.0, 1 - len(broken) / columns) if columns else None,
            "100 × (1 − schema changes against the reference ÷ columns)",
            [c.message for c in broken[:5]] or ["The schema matches the reference."],
        )
    return None, "Needs schema rules in a contract, or a reference dataset", ["No evidence."]


def _stability(drift: DriftResult | None) -> tuple[float | None, str, list[str]]:
    formula = "100 × (1 − (significant + ½ potential) ÷ evaluated columns); relations between columns count as one more"
    if drift is None:
        return None, formula, ["No reference dataset was compared."]
    penalty, evaluated = 0.0, 0
    value = {DriftClass.SIGNIFICANT: 1.0, DriftClass.POTENTIAL: 0.5}
    for f in drift.features:
        if f.classification is DriftClass.INSUFFICIENT and f.missingness.classification is DriftClass.NONE:
            continue
        evaluated += 1
        # Value drift and missingness drift in one column count once.
        penalty += max(value.get(f.classification, 0.0), value.get(f.missingness.classification, 0.0))
    for n in drift.not_compared:
        if n.missingness.classification is not DriftClass.NONE:
            evaluated += 1
            penalty += value[n.missingness.classification]
    if evaluated == 0:
        return None, formula, ["No column had enough data to compare."]
    if drift.compared_relationships:
        evaluated += 1
        penalty += max((value[r.classification] for r in drift.relationships), default=0.0)
    details = [f"{len(drift.significant_features)} significant and {len(drift.potential_features)} potential drifts."]
    if drift.relationships:
        details.append(f"{len(drift.relationships)} pairs of columns no longer go together as before.")
    if drift.missingness_drift:
        details.append(f"Missingness changed in: {', '.join(drift.missingness_drift[:5])}.")
    return 100 * (1 - penalty / evaluated), formula, details


def score_quality(
    profile: DatasetProfile,
    ingest: IngestResult,
    contract: ContractOutcome | None = None,
    drift: DriftResult | None = None,
    weights: ScoringWeights | None = None,
) -> QualityScore:
    weights = weights or ScoringWeights()
    measured = {
        "completeness": _completeness(profile),
        "validity": _validity(profile, contract),
        "uniqueness": _uniqueness(profile, contract),
        "consistency": _consistency(profile, ingest),
        "schema_compliance": _schema(contract, drift),
        "statistical_stability": _stability(drift),
    }
    total = sum(getattr(weights, name) for name in DIMENSIONS)
    available = sum(getattr(weights, name) for name in DIMENSIONS if measured[name][0] is not None)
    dimensions = []
    for name in DIMENSIONS:
        score, formula, details = measured[name]
        weight = getattr(weights, name)
        effective = weight / available if score is not None and available else 0.0
        dimensions.append(
            DimensionScore(
                name=name,
                score=None if score is None else round(max(0.0, min(100.0, score)), 4),
                weight=weight / total,
                effective_weight=effective,
                contribution=round(effective * (score or 0.0), 4),
                formula=formula,
                details=details,
            )
        )
    critical = contract.result.failed_by_severity["critical"] if contract else 0
    return QualityScore(
        overall=round(sum(d.contribution for d in dimensions), 2) if available else None,
        coverage=available / total,
        dimensions=dimensions,
        critical_violations=critical,
        warning=f"{critical} critical contract violation{'s exist' if critical != 1 else ' exists'} regardless of this score."
        if critical
        else None,
    )
