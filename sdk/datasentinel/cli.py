"""Command line for DataSentinel.

Exit codes:
  0  success; for gate, validate and drift: nothing blocks the release
  1  the quality gate returned BLOCK
  2  wrong usage
  3  the gate returned WARNING and --fail-on-warning was given
  4  the server refused the request or could not be reached
  5  the analysis failed or did not finish in time
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

from . import __version__
from .client import DataSentinel
from .errors import AnalysisFailed, DataSentinelError, WaitTimeout
from .models import Decision, Version

KEEP = "keep this CSV column exactly as written, such as a label None or 007; may be repeated"
OK, BLOCKED, USAGE, WARNED, SERVER, FAILED = 0, 1, 2, 3, 4, 5
_COLOURS = {"PASS": "32", "WARNING": "33", "BLOCK": "31"}


def _paint(text: str, status: str) -> str:
    if not sys.stdout.isatty() or "NO_COLOR" in os.environ:
        return text
    return f"\033[1;{_COLOURS[status]}m{text}\033[0m"


def _json(data: Any) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _rows(rows: list[list[Any]]) -> None:
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    for row in rows:
        print("  ".join(str(cell).ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())


def _version_id(client: DataSentinel, dataset: str, number: int | None) -> str | None:
    if number is None:
        return None
    versions: list[Version] = client.datasets.versions(dataset)
    for version in versions:
        if version.number == number:
            return version.id
    raise DataSentinelError(f"'{dataset}' has no version {number}.")


def _exit_code(status: str | None, fail_on_warning: bool) -> int:
    if status == "BLOCK":
        return BLOCKED
    return WARNED if status == "WARNING" and fail_on_warning else OK


def _print_decision(decision: Decision) -> None:
    score = "no score" if decision.quality_score is None else f"quality score {decision.quality_score:.1f}"
    print(f"{_paint(decision.status, decision.status)}  {score}  {decision.summary}")
    for title, findings in (
        ("Blocking", decision.blocking), ("Warnings", decision.warnings), ("Ignored by the policy", decision.ignored),
    ):  # fmt: skip
        if findings:
            print(f"\n{title}:")
            for finding in findings:
                print(f"  [{finding.severity}] {finding.message}")
    if decision.in_plain_words and decision.status != "PASS":
        start = [line for line in decision.in_plain_words if line.startswith("Start here")]
        print("\n" + "\n".join(start or decision.in_plain_words[-1:]))
    print(f"\nAnalysis {decision.analysis_id}")


def upload(client: DataSentinel, args: argparse.Namespace) -> int:
    dataset = client.datasets.upload(
        args.file, args.name, project=args.project, target_column=args.target, source=args.source, note=args.note,
        encoding=args.encoding, delimiter=args.delimiter, text_columns=args.text_column,
    )  # fmt: skip
    version = dataset.uploaded_version
    assert version is not None
    if args.json:
        _json({"dataset": dataset.raw, "version": version.raw, "deduplicated": dataset.deduplicated})
        return OK
    state = "already stored as" if dataset.deduplicated else "stored as"
    print(f"{args.file} {state} {dataset.name} v{version.number}")
    print(f"{version.row_count:,} rows, {version.column_count} columns, sha256 {version.sha256[:16]}…")
    print(f"dataset id: {dataset.id}")
    return OK


def datasets(client: DataSentinel, args: argparse.Namespace) -> int:
    found = client.datasets.list(search=args.search)
    if args.json:
        _json([d.raw for d in found])
    elif not found:
        print("No datasets.")
    else:
        rows: list[list[Any]] = [["NAME", "VERSIONS", "ROWS", "STATUS", "SCORE"]]
        for d in found:
            score = "-" if d.quality_score is None else f"{d.quality_score:.1f}"
            rows.append(
                [
                    d.name,
                    d.version_count,
                    f"{d.latest_version.row_count:,}" if d.latest_version else "-",
                    d.status,
                    score,
                ]
            )
        _rows(rows)
    return OK


def profile(client: DataSentinel, args: argparse.Namespace) -> int:
    result = client.profile(
        args.dataset, version_id=_version_id(client, args.dataset, args.version), timeout=args.timeout
    )
    if args.json:
        _json(result.raw)
        return OK
    print(
        f"{result.row_count:,} rows, {result.column_count} columns, {result.missing_fraction:.2%} missing, {result.duplicate_rows:,} duplicate rows\n"
    )
    rows: list[list[Any]] = [["COLUMN", "TYPE", "MISSING", "UNIQUE", "SUMMARY"]]
    for name, c in result.columns.items():
        summary = ""
        if c["numeric"] and c["numeric"]["mean"] is not None:
            n = c["numeric"]
            summary = f"mean {n['mean']:.4g}, median {n['median']:.4g}, range {n['min']:.4g} to {n['max']:.4g}"
        elif c["categorical"]:
            summary = ", ".join(f"{v['value']} {v['fraction']:.0%}" for v in c["categorical"]["top_values"][:3])
        elif c["datetime"]:
            summary = f"{c['datetime']['min']} to {c['datetime']['max']}"
        rows.append([name, c["logical_type"], f"{c['missing_fraction']:.1%}", f"{c['unique_count']:,}", summary])
    _rows(rows)
    if result.observations:
        print("\nObservations:")
        for message in result.observations:
            print(f"  - {message}")
    return OK


def validate(client: DataSentinel, args: argparse.Namespace) -> int:
    analysis = client.validate(
        args.dataset, args.contract, version_id=_version_id(client, args.dataset, args.version), timeout=args.timeout
    )
    results = (analysis.result or {})["validation"]
    blocking = [r for r in analysis.failed_rules if r["severity"] == "critical"]
    if args.json:
        _json(results)
    else:
        print(f"{results['passed']} rules passed, {results['failed']} failed")
        for r in analysis.failed_rules:
            print(f"  [{r['severity']}] {r['description']}\n      {r['actual']}")
        print(f"\nAnalysis {analysis.id}")
    if blocking:
        return BLOCKED
    return WARNED if analysis.failed_rules and args.fail_on_warning else OK


def drift(client: DataSentinel, args: argparse.Namespace) -> int:
    analysis = client.compare(
        args.dataset, _version_id(client, args.reference_dataset or args.dataset, args.reference),
        version_id=_version_id(client, args.dataset, args.version), timeout=args.timeout,
    )  # fmt: skip
    result = (analysis.result or {})["drift"]
    relations = result.get("relationships", [])
    if args.json:
        _json(result)
    else:
        print(
            f"{result['classification'].replace('_', ' ')}: {len(analysis.drifted_features)} of {result['compared_features']} features"
            + (f", {len(relations)} broken or changed relations" if relations else "")
            + "\n"
        )
        rows: list[list[Any]] = [["COLUMN", "RESULT", "PSI", "MOVED BY", "ADJUSTED P"]]

        def number(value: float | None, digits: int = 3) -> str:
            return "-" if value is None else f"{value:.{digits}f}"

        def moved(f: dict[str, Any]) -> str:
            if f["wasserstein_normalized"] is not None:
                return f"{f['wasserstein_normalized']:.2f} σ"
            share = f.get("share_moved")
            return "-" if share is None else f"{share:.1%} of rows"

        def side(name: str, level: str | None) -> str:
            return f"{name} = {level}" if level else name

        for f in result["features"]:
            q = f["tests"][0]["q_value"] if f["tests"] else None
            label = f["feature"] + (" (label)" if f["role"] == "label" else "")
            rows.append(
                [
                    label,
                    f["classification"].replace("_", " "),
                    number(f["psi"]),
                    moved(f),
                    number(q, 4),
                ]
            )
        _rows(rows)
        for r in relations:
            pair = f"{side(r['a'], r.get('a_level'))} and {side(r['b'], r.get('b_level'))}"
            print(f"  relation: {pair}, correlation {r['reference']:+.2f}, now {r['current']:+.2f}")
        for change in result["schema_changes"]:
            print(f"  schema: {change['message']}")
        print(f"\nAnalysis {analysis.id}")
    return _exit_code(analysis.decision, args.fail_on_warning)


def gate(client: DataSentinel, args: argparse.Namespace) -> int:
    dataset = args.dataset
    version_id = None
    if args.file:
        uploaded = client.datasets.upload(
            args.file, dataset, source=args.source, note=args.note, encoding=args.encoding, delimiter=args.delimiter,
            text_columns=args.text_column,
        )  # fmt: skip
        assert uploaded.uploaded_version is not None
        dataset, version_id = uploaded.id, uploaded.uploaded_version.id
    else:
        version_id = _version_id(client, dataset, args.version)
    decision = client.quality_gate(
        dataset, contract=args.contract, policy=args.policy, version_id=version_id,
        reference_version_id=_version_id(client, dataset, args.reference), timeout=args.timeout,
    )  # fmt: skip
    if args.report:
        kind = {".html": "html", ".json": "json"}.get(Path(args.report).suffix.lower(), "markdown")
        Path(args.report).write_text(client.analyses.report(decision.analysis_id, kind), encoding="utf-8")
    if args.json:
        _json(decision.raw)
    else:
        _print_decision(decision)
    return _exit_code(decision.status, args.fail_on_warning)


def clean(client: DataSentinel, args: argparse.Namespace) -> int:
    client.profile(args.dataset, version_id=_version_id(client, args.dataset, args.version), timeout=args.timeout)
    plan = client.datasets.cleaning_plan(args.dataset, version_id=_version_id(client, args.dataset, args.version))
    if args.json:
        _json({"steps": plan.steps, "script": plan.script})
        return OK
    if args.output:
        Path(args.output).write_text(plan.script, encoding="utf-8")
    for heading, active in (("Repairs in the script", True), ("Left for you to decide", False)):
        steps = [s for s in plan.steps if s["active"] is active]
        if steps:
            print(f"{heading}:")
            for s in steps:
                amount = f" ({s['affected']:,})" if s["affected"] else ""
                print(f"  - {s['title']}{': ' + s['column'] if s['column'] else ''}{amount}")
    if not plan.steps:
        print("Nothing to repair.")
    print(f"\nWrote {args.output}. Read it, then run it on your file." if args.output else "\n" + plan.script)
    return OK


def history(client: DataSentinel, args: argparse.Namespace) -> int:
    found = client.datasets.history(args.dataset, args.column)
    if args.json:
        _json(found)
        return OK

    def share(value: float | None) -> str:
        return "-" if value is None else f"{value:.1%}"

    def number(value: float | None) -> str:
        return "-" if value is None else f"{value:.4g}"

    if args.column:
        rows: list[list[Any]] = [["VERSION", "TYPE", "MISSING", "UNIQUE", "5%", "MEDIAN", "95%", "MOST COMMON"]]
        for p in found["series"]:
            top = "-" if p["top_value"] is None else f"{p['top_value']} ({share(p['top_fraction'])})"
            rows.append(
                [f"v{p['number']}", p["logical_type"], share(p["missing_fraction"]), f"{p['unique_count']:,}",
                 number(p["low"]), number(p["median"]), number(p["high"]), top]
            )  # fmt: skip
        if not found["series"]:
            raise DataSentinelError(f"No profiled version has a column named '{args.column}'.")
    else:
        rows = [["VERSION", "ROWS", "COLUMNS", "MISSING", "DUPLICATES", "SCORE", "DECISION", "DRIFT"]]
        for p in found["points"]:
            score = "-" if p["quality_score"] is None else f"{p['quality_score']:.1f}"
            rows.append(
                [f"v{p['number']}", f"{p['row_count']:,}", p["column_count"], share(p["missing_fraction"]),
                 share(p["duplicate_fraction"]), score, p["decision"] or "-", (p["drift"] or "-").replace("_", " ")]
            )  # fmt: skip
    _rows(rows)
    return OK


def report(client: DataSentinel, args: argparse.Namespace) -> int:
    text = client.analyses.report(args.analysis, args.format)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(text)
    return OK


def contract_push(client: DataSentinel, args: argparse.Namespace) -> int:
    try:
        body = yaml.safe_load(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise DataSentinelError(f"Cannot read {args.file}: {error}") from error
    except yaml.YAMLError as error:
        raise DataSentinelError(f"{args.file} is not valid YAML or JSON.") from error
    if not isinstance(body, dict) or not isinstance(body.get("rules"), list):
        raise DataSentinelError(f"{args.file} needs a top-level 'rules' list.")
    name = args.name or body.get("name")
    if not name:
        raise DataSentinelError("Give the contract a name in the file or with --name.")
    saved = client.contracts.save(name, body["rules"], description=body.get("description", ""), note=args.note)
    print(f"{saved.name} v{saved.version}, {len(saved.rules)} rules")
    return OK


def contract_pull(client: DataSentinel, args: argparse.Namespace) -> int:
    found = client.contracts.get(args.contract)
    print(yaml.safe_dump({"name": found.name, "rules": found.rules}, sort_keys=False, allow_unicode=True), end="")
    return OK


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(
        prog="datasentinel",
        description="Check whether data is trustworthy before models depend on it.",
        epilog=(__doc__ or "").split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    top.add_argument("--url", help="server address (default: $DATASENTINEL_URL or http://localhost:8000)")
    # The key is taken from the environment: arguments show up in process lists.
    top.add_argument("--version", action="version", version=f"datasentinel {__version__}")
    commands = top.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def add(name: str, run: Any, text: str, *, wait: bool = False, gating: bool = False) -> argparse.ArgumentParser:
        p = commands.add_parser(name, help=text, description=text)
        p.set_defaults(run=run)
        p.add_argument("--json", action="store_true", help="print the full result as JSON")
        if wait:
            p.add_argument(
                "--timeout", type=float, default=1800, metavar="SECONDS", help="give up waiting after this long"
            )
        if gating:
            p.add_argument("--fail-on-warning", action="store_true", help="exit with 3 when there are warnings")
        return p

    p = add("upload", upload, "Upload a CSV or Parquet file as a dataset or as its next version.")
    p.add_argument("file")
    p.add_argument("--name", help="dataset name (default: file name)")
    p.add_argument("--project", default="default")
    p.add_argument("--target", metavar="COLUMN", help="label column")
    p.add_argument("--source", default="", help="where the file came from, for lineage")
    p.add_argument("--note", default="")
    p.add_argument("--encoding", default="utf-8")
    p.add_argument("--delimiter", help="detected when omitted")
    p.add_argument("--text-column", action="append", default=[], metavar="COLUMN", help=KEEP)

    p = add("datasets", datasets, "List datasets with their status.")
    p.add_argument("--search")

    p = add("profile", profile, "Show the profile of a dataset.", wait=True)
    p.add_argument("dataset", help="name or id")
    p.add_argument("--version", type=int, metavar="N")

    p = add(
        "validate",
        validate,
        "Check a dataset against a contract. Critical failures exit with 1.",
        wait=True,
        gating=True,
    )
    p.add_argument("dataset", help="name or id")
    p.add_argument("--contract", help="name or id (default: the dataset's contract)")
    p.add_argument("--version", type=int, metavar="N")

    for name, text in (("drift", "Compare a version with a reference version."), ("compare", "Same as drift.")):
        p = add(name, drift, text, wait=True, gating=True)
        p.add_argument("dataset", help="name or id")
        p.add_argument("--version", type=int, metavar="N", help="current version (default: latest)")
        p.add_argument("--reference", type=int, metavar="N", help="reference version (default: the baseline)")
        p.add_argument("--reference-dataset", help="take the reference from another dataset")

    p = add("gate", gate, "Run the full quality gate. Exits with 1 on BLOCK.", wait=True, gating=True)
    p.add_argument("dataset", help="name or id")
    p.add_argument("--file", help="upload this file first and check it")
    p.add_argument("--version", type=int, metavar="N")
    p.add_argument("--reference", type=int, metavar="N")
    p.add_argument("--contract")
    p.add_argument("--policy")
    p.add_argument("--report", metavar="PATH", help="also write a report (.md, .html or .json)")
    p.add_argument("--source", default="")
    p.add_argument("--note", default="")
    p.add_argument("--encoding", default="utf-8", help="of --file")
    p.add_argument("--delimiter", help="of --file; detected when omitted")
    p.add_argument("--text-column", action="append", default=[], metavar="COLUMN", help="of --file; " + KEEP)

    p = add("clean", clean, "Write a pandas script that repairs what the profile found.", wait=True)
    p.add_argument("dataset", help="name or id")
    p.add_argument("--version", type=int, metavar="N")
    p.add_argument("--output", metavar="PATH", help="write the script here instead of printing it")

    p = add("history", history, "Show how a dataset developed over its versions.")
    p.add_argument("dataset", help="name or id")
    p.add_argument("--column", help="follow this column")

    p = add("report", report, "Print or save the report of an analysis.")
    p.add_argument("analysis", help="analysis id")
    p.add_argument("--format", choices=["markdown", "html", "json"], default="markdown")
    p.add_argument("--output", metavar="PATH")

    p = add("contract-push", contract_push, "Create or update a contract from a YAML or JSON file.")
    p.add_argument("file")
    p.add_argument("--name")
    p.add_argument("--note", default="")

    p = add("contract-pull", contract_pull, "Print a contract as YAML.")
    p.add_argument("contract", help="name or id")
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        with DataSentinel(api_url=args.url) as client:
            code: int = args.run(client, args)
            return code
    except (AnalysisFailed, WaitTimeout) as error:
        print(f"error: {error}", file=sys.stderr)
        return FAILED
    except DataSentinelError as error:
        print(f"error: {error}", file=sys.stderr)
        return SERVER
    except BrokenPipeError:
        sys.stderr.close()
        return OK
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
