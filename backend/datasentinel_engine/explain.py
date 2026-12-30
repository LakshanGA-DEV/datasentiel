"""Readable explanations built from results by fixed templates.

Every number in a sentence is read from a result object. Possible causes are
kept apart from observations and worded as things to check, because a change
in a distribution says nothing about why it happened.
"""

from __future__ import annotations

from .anomaly import AnomalyResult
from .contracts.evaluator import ContractResult
from .drift.detector import DriftClass, DriftResult, FeatureDrift
from .drift.detector import format_p as _p
from .gate import GateDecision
from .labels import LabelCheck
from .profiling import DatasetProfile
from .types import Model, Severity

_LABEL = {
    DriftClass.NONE: "no significant distribution change",
    DriftClass.POTENTIAL: "a potential distribution change",
    DriftClass.SIGNIFICANT: "a significant distribution change",
    DriftClass.INSUFFICIENT: "too little evidence to judge a change",
}


class Explanation(Model):
    subject: str
    source: str
    severity: Severity
    headline: str
    observed: list[str]
    possible_causes: list[str]
    next_steps: list[str]


def _number(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value and (abs(value) >= 1e6 or abs(value) < 1e-3):
        return f"{value:.3g}"
    return f"{value:,.3f}".rstrip("0").rstrip(".")


def explain_feature(f: FeatureDrift) -> Explanation:
    observed: list[str] = []
    causes: list[str] = []
    steps: list[str] = []
    drifted = f.classification in (DriftClass.POTENTIAL, DriftClass.SIGNIFICANT)
    if f.classification is DriftClass.INSUFFICIENT:
        observed += f.reasons
        steps.append("Collect more rows or lower the minimum sample size, knowing that this weakens the conclusion.")
    elif f.summary.get("reference_share_above_q3") is not None:
        s = f.summary
        observed.append(
            f"The mean moved from {_number(s['reference_mean'])} to {_number(s['current_mean'])} "
            f"(95% interval for the difference: {_number(s['mean_difference_low'])} to {_number(s['mean_difference_high'])})."
        )
        above = (s["current_share_above_q3"] or 0) - (s["reference_share_above_q3"] or 0)
        below = (s["current_share_below_q1"] or 0) - (s["reference_share_below_q1"] or 0)
        if drifted and above > 0.03 and above >= below:
            observed.append(
                f"{s['current_share_above_q3']:.1%} of current values lie in the upper range (above "
                f"{_number(s['reference_q3'])}), compared with {s['reference_share_above_q3']:.1%} in the reference."
            )
        elif drifted and below > 0.03:
            observed.append(
                f"{s['current_share_below_q1']:.1%} of current values lie in the lower range (below "
                f"{_number(s['reference_q1'])}), compared with {s['reference_share_below_q1']:.1%} in the reference."
            )
        observed += f.reasons
        if drifted:
            causes = [
                "The population or period being sampled changed.",
                "A unit, scale or default value changed upstream.",
                "A filter or join now keeps different records.",
            ]
            steps = [
                f"Compare '{f.feature}' by source, region or date to find where the change starts.",
                "Check recent changes to the ingestion code and to upstream systems.",
                "If the change is real, evaluate the model on recent data before retraining.",
            ]
    else:
        observed += f.reasons
        if f.unseen_categories:
            observed.append("New categories: " + ", ".join(f"'{v}'" for v in f.unseen_categories[:5]) + ".")
        if f.vanished_categories:
            observed.append(
                "Categories no longer present: " + ", ".join(f"'{v}'" for v in f.vanished_categories[:5]) + "."
            )
        if drifted:
            causes = [
                "The mix of customers, products or sources changed.",
                "Labels were renamed, merged or spelled differently.",
            ]
            steps = [
                f"Review the category shares of '{f.feature}' side by side.",
                "Check how your encoder treats categories it has not seen.",
            ]
    if f.missingness.classification is not DriftClass.NONE:
        m = f.missingness
        observed.append(f"Missing values went from {m.reference_fraction:.1%} to {m.current_fraction:.1%}{m.note}.")
        causes.append("A source stopped sending this field, or a join stopped matching.")
        steps.append(f"Find the first load in which '{f.feature}' was missing more often.")
    subject = "Label" if f.role == "label" else "Feature"
    return Explanation(
        subject=f.feature,
        source=f"drift.features.{f.feature}",
        severity=f.severity,
        headline=f"{subject} '{f.feature}' shows {_LABEL[f.classification]} between the reference and current datasets.",
        observed=observed,
        possible_causes=causes,
        next_steps=steps,
    )


def plain_summary(
    decision: GateDecision, contract: ContractResult | None, drift: DriftResult | None, explanations: list[Explanation]
) -> list[str]:
    """What the result means and what to do first, in a few sentences."""
    status = decision.status.value
    lines = [
        {
            "PASS": "You can use this version. Every release condition of the policy is met.",
            "WARNING": "You can use this version, but look at the points below first.",
            "BLOCK": "Do not train on this version or release it yet.",
        }[status]
    ]
    # The score only repeats what the other findings already say.
    findings = [f for f in [*decision.blocking, *decision.warnings] if f.check != "quality_score"]
    if findings:
        shown = findings[:3]
        lines += [f.message for f in shown]
        if len(findings) > len(shown):
            more = len(findings) - len(shown)
            lines.append(f"{more} more point{'s' if more > 1 else ''} {'are' if more > 1 else 'is'} listed below.")
        sources = {f.evidence for f in shown}
        steps = [e.next_steps[0] for e in explanations if e.source in sources and e.next_steps]
        if steps:
            lines.append(f"Start here: {steps[0]}")
    unknown = []
    if contract is None:
        unknown.append("no contract said what valid values look like")
    if drift is None:
        unknown.append("nothing was compared with a reference")
    if unknown:
        lines.append(f"Keep in mind: {' and '.join(unknown)}.")
    return lines


def explain_all(
    profile: DatasetProfile,
    contract: ContractResult | None,
    drift: DriftResult | None,
    anomalies: AnomalyResult | None,
    labels: LabelCheck | None = None,
) -> list[Explanation]:
    items: list[Explanation] = []
    for r in contract.results if contract else []:
        if r.status == "fail":
            rows = ", ".join(str(e["row"]) for e in r.evidence if "row" in e)
            items.append(
                Explanation(
                    subject=r.column or r.rule_id,
                    source=f"validation.results.{r.rule_id}",
                    severity=r.severity,
                    headline=f"Contract rule '{r.rule_id}' fails: {r.description}.",
                    observed=[r.actual] + ([f"First affected rows: {rows}."] if rows else []),
                    possible_causes=[],
                    next_steps=[r.recommendation],
                )
            )
    for f in drift.features if drift else []:
        if f.classification is not DriftClass.NONE or f.missingness.classification is not DriftClass.NONE:
            items.append(explain_feature(f))
    for n in drift.not_compared if drift else []:
        if n.missingness.classification is not DriftClass.NONE:
            m = n.missingness
            items.append(
                Explanation(
                    subject=n.column,
                    source=f"drift.missingness.{n.column}",
                    severity=Severity.HIGH if m.classification is DriftClass.SIGNIFICANT else Severity.MEDIUM,
                    headline=f"'{n.column}' is missing at a different rate than in the reference.",
                    observed=[
                        f"Missing values went from {m.reference_fraction:.1%} to {m.current_fraction:.1%}{m.note}.",
                        n.reason,
                    ],
                    possible_causes=["A source stopped sending this field, or a join stopped matching."],
                    next_steps=[f"Find the first load in which '{n.column}' was missing more often."],
                )
            )
    for pair in drift.relationships if drift else []:
        items.append(
            Explanation(
                subject=f"{pair.a} and {pair.b}",
                source=f"drift.relationships.{pair.a}.{pair.b}",
                severity=pair.severity,
                headline=f"{pair.pair} no longer go together as they did.",
                observed=[
                    f"Their correlation went from {pair.reference:+.2f} to {pair.current:+.2f} (adjusted p {_p(pair.q_value)}).",
                    "Each column can look unchanged on its own while this happens.",
                ],
                possible_causes=[
                    "Rows were joined, sorted or shuffled wrongly, so values ended up on the wrong record.",
                    "One of the two columns is now computed differently or filled with defaults.",
                    "The population changed.",
                ],
                next_steps=[
                    f"Pick a few records and compare '{pair.a}' and '{pair.b}' with the source system.",
                    "Check recent joins and sorts in the pipeline before training: a model relies on such relations.",
                ],
            )
        )
    for c in profile.columns:
        certain = [p for p in c.placeholders if p.certain]
        if certain:
            items.append(
                Explanation(
                    subject=c.name,
                    source=f"profile.columns.{c.name}.placeholders",
                    severity=Severity.HIGH if c.hidden_missing >= 0.05 * c.count else Severity.MEDIUM,
                    headline=f"'{c.name}' holds placeholders instead of missing values.",
                    observed=[f"'{p.value}' appears {p.count:,} times ({p.fraction:.1%}). {p.reason}" for p in certain],
                    possible_causes=["The export writes a filler where nothing was known."],
                    next_steps=[
                        "Turn these values into real missing values before computing means or training.",
                        "Add a range or allowed-values rule so that new placeholders are caught.",
                    ],
                )
            )
    for hint in profile.leakage:
        items.append(
            Explanation(
                subject=hint.column,
                source="profile.leakage",
                severity=Severity.HIGH,
                headline=f"'{hint.column}' may give the label away.",
                observed=[hint.message],
                possible_causes=["It is a copy of the label, or it is recorded after the outcome is known."],
                next_steps=[
                    f"Ask when '{hint.column}' is filled in. If that is after the outcome, leave it out of training."
                ],
            )
        )
    if drift:
        for change in drift.schema_changes:
            items.append(
                Explanation(
                    subject=change.column or "schema",
                    source="drift.schema_changes",
                    severity=change.severity,
                    headline=change.message,
                    observed=[change.message],
                    possible_causes=["The export or the upstream table definition changed."],
                    next_steps=["Confirm the change with the owner of the source before training on this data."],
                )
            )
    if profile.duplicate_rows:
        items.append(
            Explanation(
                subject="rows",
                source="profile.duplicate_rows",
                severity=Severity.MEDIUM,
                headline=f"{profile.duplicate_rows:,} rows repeat an earlier row exactly.",
                observed=[f"Duplicates make up {profile.duplicate_fraction:.2%} of {profile.row_count:,} rows."],
                possible_causes=["The same extract was loaded twice.", "A join multiplied rows."],
                next_steps=["Remove duplicates before splitting data, so copies do not land in both train and test."],
            )
        )
    if labels and labels.suspects and labels.reliability == "reliable":
        first = labels.listed[0]
        items.append(
            Explanation(
                subject=labels.column,
                source="labels.listed",
                severity=Severity.MEDIUM,
                headline=f"{labels.suspects:,} labels in '{labels.column}' are probably wrong.",
                observed=[
                    f"Row {first.row} says '{first.given}', but rows like it say '{first.suggested}'.",
                    f"In a test with {labels.self_test.planted if labels.self_test else 0:,} labels swapped on purpose, the "
                    f"check noticed {labels.self_test.found if labels.self_test else 0:.0%} of them.",
                ],
                possible_causes=["Labels were entered by hand, joined to the wrong row, or given by an older rule."],
                next_steps=[
                    "Look at the listed rows, the most likely ones first, and correct what is wrong.",
                    "A mistake that runs through the whole dataset is not found this way. Write a rule for what must hold.",
                ],
            )
        )
    if anomalies and anomalies.anomalous_rows:
        top = [f.feature for f in anomalies.by_feature if f.count][:3]
        items.append(
            Explanation(
                subject="unusual rows",
                source="anomalies",
                severity=Severity.LOW,
                headline=f"{anomalies.anomalous_rows:,} rows contain unusual values. This does not mean they are wrong.",
                observed=[f"That is {anomalies.anomalous_fraction:.2%} of rows."]
                + ([f"Most affected columns: {', '.join(dict.fromkeys(top))}."] if top else []),
                possible_causes=["Rare but valid cases.", "Entry errors, unit mix-ups or sentinel values."],
                next_steps=["Review the highest-scoring rows. Turn confirmed errors into contract rules."],
            )
        )
    items.sort(key=lambda e: (e.severity.rank, e.source))
    return items
