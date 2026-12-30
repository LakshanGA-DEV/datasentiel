"""Render a finished analysis as Markdown or as a self-contained HTML page."""

from __future__ import annotations

import html
from typing import Any

from .anomaly import AnomalyResult
from .drift.detector import DriftResult
from .gate import Finding, GateDecision
from .labels import LabelCheck
from .pipeline import AnalysisResult
from .types import Model


class ReportContext(Model):
    """Identifiers printed on the report so that it can be traced back."""

    analysis_id: str
    dataset: str
    version: int
    content_hash: str
    schema_fingerprint: str
    reference: str | None
    contract: str | None
    policy: str
    engine_version: str
    analysed_at: str


def _sections(d: GateDecision) -> list[tuple[str, list[Finding]]]:
    return [
        ("Blocking violations", d.blocking),
        ("Warnings", d.warnings),
        ("Noted, but ignored by the policy", d.ignored),
    ]


def _cell(value: Any) -> str:
    # Keep user-controlled text from breaking tables or injecting markup.
    text = "–" if value is None else str(value)
    return html.escape(text, quote=False).replace("|", "\\|").replace("\n", " ").replace("`", "'")


def _table(header: list[str], rows: list[list[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows] + [""]


_PAIR_HEADER = ["Columns", "Result", "Correlation before", "Correlation now", "Adjusted p"]


def _pair_rows(drift: DriftResult) -> list[list[Any]]:
    return [
        [
            r.pair,
            r.classification.value.replace("_", " "),
            f"{r.reference:+.2f}",
            f"{r.current:+.2f}",
            _fmt(r.q_value, 4),
        ]
        for r in drift.relationships
    ]


def _strongest(result: AnalysisResult) -> list[list[Any]]:
    def side(name: str, level: str | None) -> str:
        return name + (f" = {level}" if level else "")

    found = result.profile.relationships.strongest[:10] if result.profile.relationships else []
    return [[f"{side(r.a, r.a_level)} and {side(r.b, r.b_level)}", f"{r.strength:+.2f}"] for r in found]


_LABEL_HEADER = ["Row", "Label", "Rows like it say", "Chance that it is wrong"]


def _label_rows(labels: LabelCheck) -> list[list[object]]:
    return [[f"{x.row:,}", x.given, x.suggested, f"{x.probability:.0%}"] for x in labels.listed[:50]]


def _label_text(labels: LabelCheck) -> str:
    if labels.status == "not_checked" or labels.reliability == "none":
        return labels.reason
    test = labels.self_test
    text = f"{labels.suspects:,} of {labels.checked:,} labels in '{labels.column}' "
    text += (
        "are probably wrong."
        if labels.reliability == "reliable"
        else "look odd. About half of such hints are right here."
    )
    if test:
        text += f" The check noticed {test.found:.0%} of {test.planted:,} labels that it had swapped itself."
    return text + (" The 50 most likely ones:" if labels.suspects > 50 else "")


def _anomaly_text(a: AnomalyResult) -> str:
    text = f"{a.anomalous_rows:,} of {a.row_count:,} rows. Unusual does not mean wrong."
    if a.records:
        text += f" First rows to look at: {', '.join(f'{r.row:,}' for r in a.records[:10])}."
    return text


def _fmt(value: float | None, digits: int = 3) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def to_markdown(result: AnalysisResult, context: ReportContext) -> str:
    d, s, p = result.decision, result.scores, result.profile
    lines = [
        f"# Data quality report: {_cell(context.dataset)} v{context.version}",
        "",
        f"**Decision: {d.status.value}** – {d.summary}",
        "",
        f"Quality score: **{_fmt(d.quality_score, 1)}** / 100, based on {s.coverage:.0%} of the configured weight.",
        "",
    ]
    if s.warning:
        lines += [f"> {s.warning}", ""]
    if result.summary:
        lines += ["## In plain words", "", *(f"- {_cell(x)}" for x in result.summary), ""]
    for title, findings in _sections(d):
        if findings:
            lines += [f"## {title}", ""]
            lines += _table(
                ["Severity", "Finding", "Evidence"], [[f.severity.value, f.message, f.evidence] for f in findings]
            )
    lines += ["## Score breakdown", ""]
    lines += _table(
        ["Dimension", "Score", "Weight used", "Points", "How it is computed"],
        [
            [x.name.replace("_", " "), "no evidence" if x.score is None else _fmt(x.score, 1),
             f"{x.effective_weight:.0%}", _fmt(x.contribution, 1), x.formula]
            for x in s.dimensions
        ],
    )  # fmt: skip
    lines += ["## Dataset", ""]
    lines += _table(
        ["Rows", "Columns", "Missing cells", "Duplicate rows"],
        [[f"{p.row_count:,}", p.column_count, f"{p.missing_fraction:.2%}", f"{p.duplicate_rows:,}"]],
    )
    if result.validation:
        v = result.validation
        lines += [f"## Contract: {v.passed} passed, {v.failed} failed", ""]
        lines += _table(
            ["Status", "Severity", "Expected", "Actual"],
            [[r.status, r.severity.value, r.expected, r.actual]
             for r in sorted(v.results, key=lambda r: (r.status, r.severity.rank))],
        )  # fmt: skip
    if result.drift:
        lines += [f"## Drift against {_cell(context.reference)}", ""]
        lines += _table(
            ["Column", "Result", "PSI", "JSD", "Wasserstein (σ)", "Adjusted p", "Samples"],
            [
                [f.feature + (" (label)" if f.role == "label" else ""), f.classification.value.replace("_", " "),
                 _fmt(f.psi), _fmt(f.js_divergence), _fmt(f.wasserstein_normalized),
                 _fmt(f.tests[0].q_value, 4) if f.tests else "–", f"{f.reference_size:,} / {f.current_size:,}"]
                for f in result.drift.features
            ],
        )  # fmt: skip
        for n in result.drift.not_compared:
            lines.append(f"- {_cell(n.column)} was not compared. {_cell(n.reason)}")
        lines.append("")
        if result.drift.relationships:
            lines += ["### Relations that changed", ""]
            lines += _table(_PAIR_HEADER, _pair_rows(result.drift))
    if result.profile.relationships and result.profile.relationships.strongest:
        lines += ["## Strongest relations between columns", ""]
        lines += _table(["Columns", "Strength"], _strongest(result))
    if result.anomalies:
        a = result.anomalies
        lines += [
            "## Unusual rows",
            "",
            _anomaly_text(a),
            "",
        ]
    if result.labels:
        lines += ["## Labels", "", _cell(_label_text(result.labels)), ""]
        if result.labels.listed:
            lines += _table(_LABEL_HEADER, _label_rows(result.labels))
    if result.explanations:
        lines += ["## Explanations", ""]
        for e in result.explanations:
            lines += [f"### {_cell(e.headline)}", "", "Observed:", ""]
            lines += [f"- {_cell(x)}" for x in e.observed]
            if e.possible_causes:
                lines += ["", "Possible causes (not verified):", ""] + [f"- {_cell(x)}" for x in e.possible_causes]
            if e.next_steps:
                lines += ["", "Next steps:", ""] + [f"- {_cell(x)}" for x in e.next_steps]
            lines.append("")
    lines += ["## Provenance", ""]
    lines += _table(
        ["Field", "Value"],
        [[k.replace("_", " "), v] for k, v in context.model_dump().items()] + [["decision hash", d.decision_hash]],
    )
    return "\n".join(lines)


_STYLE = """
body{font:15px/1.6 system-ui,sans-serif;color:#261436;background:#fbf8fc;margin:0}
main{max-width:1000px;margin:auto;padding:40px 24px}
h1{font:600 30px/1.2 Georgia,serif;margin:0 0 6px}h2{font:600 21px Georgia,serif;margin:36px 0 10px}
h3{font-size:16px;margin:22px 0 4px}table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid #e6dcec;vertical-align:top;overflow-wrap:anywhere}
th{color:#6c5a78;font-weight:600;white-space:nowrap}.status{display:inline-block;padding:4px 14px;border-radius:99px;font-weight:700}
.PASS{background:#d8f3e3;color:#0d5c34}.WARNING{background:#ffeac2;color:#7a4b00}.BLOCK{background:#ffd9dc;color:#8d1022}
.score{font:600 46px Georgia,serif}.note{border-left:3px solid #c0392b;padding:6px 14px;background:#fff0f0}
@media print{body{background:#fff}main{padding:0}}
"""


def to_html(result: AnalysisResult, context: ReportContext) -> str:
    e = html.escape
    d, s = result.decision, result.scores

    def table(header: list[str], rows: list[list[Any]]) -> str:
        head = "".join(f"<th>{e(h)}</th>" for h in header)
        body = "".join(
            "<tr>" + "".join(f"<td>{e('–' if v is None else str(v))}</td>" for v in r) + "</tr>" for r in rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    parts = [
        f"<h1>{e(context.dataset)} <small>v{context.version}</small></h1>",
        f'<p><span class="status {d.status.value}">{d.status.value}</span> {e(d.summary)}</p>',
        f'<p><span class="score">{_fmt(d.quality_score, 1)}</span> / 100, based on {s.coverage:.0%} of the configured weight.</p>',
    ]
    if s.warning:
        parts.append(f'<p class="note">{e(s.warning)}</p>')
    if result.summary:
        parts.append("<h2>In plain words</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in result.summary) + "</ul>")
    for title, findings in _sections(d):
        if findings:
            parts.append(
                f"<h2>{title}</h2>"
                + table(
                    ["Severity", "Finding", "Evidence"], [[f.severity.value, f.message, f.evidence] for f in findings]
                )
            )
    parts.append("<h2>Score breakdown</h2>" + table(
        ["Dimension", "Score", "Weight used", "Points", "How it is computed"],
        [[x.name.replace("_", " "), "no evidence" if x.score is None else _fmt(x.score, 1),
          f"{x.effective_weight:.0%}", _fmt(x.contribution, 1), x.formula] for x in s.dimensions]))  # fmt: skip
    if result.validation:
        parts.append(f"<h2>Contract: {result.validation.passed} passed, {result.validation.failed} failed</h2>" + table(
            ["Status", "Severity", "Expected", "Actual"],
            [[r.status, r.severity.value, r.expected, r.actual] for r in sorted(result.validation.results, key=lambda r: (r.status, r.severity.rank))]))  # fmt: skip
    if result.drift:
        parts.append(f"<h2>Drift against {e(context.reference or '')}</h2>" + table(
            ["Column", "Result", "PSI", "JSD", "Wasserstein (σ)", "Adjusted p", "Samples"],
            [[f.feature + (" (label)" if f.role == "label" else ""), f.classification.value.replace("_", " "), _fmt(f.psi), _fmt(f.js_divergence), _fmt(f.wasserstein_normalized),
              _fmt(f.tests[0].q_value, 4) if f.tests else "–", f"{f.reference_size:,} / {f.current_size:,}"] for f in result.drift.features]))  # fmt: skip
        if result.drift.not_compared:
            parts.append("<ul>" + "".join(
                f"<li>{e(n.column)} was not compared. {e(n.reason)}</li>" for n in result.drift.not_compared) + "</ul>")  # fmt: skip
        if result.drift.relationships:
            parts.append("<h3>Relations that changed</h3>" + table(_PAIR_HEADER, _pair_rows(result.drift)))
    if result.profile.relationships and result.profile.relationships.strongest:
        parts.append(
            "<h2>Strongest relations between columns</h2>" + table(["Columns", "Strength"], _strongest(result))
        )
    if result.anomalies:
        parts.append(f"<h2>Unusual rows</h2><p>{e(_anomaly_text(result.anomalies))}</p>")
    if result.labels:
        parts.append(f"<h2>Labels</h2><p>{e(_label_text(result.labels))}</p>")
        if result.labels.listed:
            parts.append(table(_LABEL_HEADER, _label_rows(result.labels)))
    if result.explanations:
        parts.append("<h2>Explanations</h2>")
        for x in result.explanations:
            parts.append(f"<h3>{e(x.headline)}</h3><ul>" + "".join(f"<li>{e(o)}</li>" for o in x.observed) + "</ul>")
            if x.possible_causes:
                parts.append("<p>Possible causes (not verified): " + e(" ".join(x.possible_causes)) + "</p>")
            if x.next_steps:
                parts.append("<p>Next steps: " + e(" ".join(x.next_steps)) + "</p>")
    parts.append("<h2>Provenance</h2>" + table(
        ["Field", "Value"], [[k.replace("_", " "), v] for k, v in context.model_dump().items()] + [["decision hash", d.decision_hash]]))  # fmt: skip
    title = e(f"{context.dataset} v{context.version} – data quality report")
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
        f'<meta name="viewport" content="width=device-width"><style>{_STYLE}</style></head>'
        f"<body><main>{''.join(parts)}</main></body></html>"
    )
