"""Schema fingerprints and schema comparison."""

from __future__ import annotations

import hashlib
import json

from .ingestion.table import ColumnSchema
from .types import LogicalType, Model, Severity


def schema_fingerprint(columns: list[ColumnSchema]) -> str:
    """Hash of column names, order and logical types.

    Physical storage details are left out on purpose: the same table saved as
    CSV and as Parquet has the same fingerprint.
    """
    payload = json.dumps([[c.name, c.logical_type.value] for c in columns], separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


class SchemaChange(Model):
    kind: str  # added | removed | type_changed | reordered
    column: str | None
    before: str | None = None
    after: str | None = None
    severity: Severity
    message: str


#: Changes that lose no information.
_WIDENING = {(LogicalType.INTEGER, LogicalType.FLOAT)}


def compare_schemas(reference: list[ColumnSchema], current: list[ColumnSchema]) -> list[SchemaChange]:
    before = {c.name: c.logical_type for c in reference}
    after = {c.name: c.logical_type for c in current}
    # A column without values has no type, so its type cannot have changed.
    untyped = {c.name for c in [*reference, *current] if c.all_missing}
    changes = [
        SchemaChange(
            kind="removed",
            column=name,
            before=kind.value,
            severity=Severity.HIGH,
            message=f"Column '{name}' ({kind.value}) exists in the reference but not in the current dataset.",
        )
        for name, kind in before.items()
        if name not in after
    ]
    changes += [
        SchemaChange(
            kind="added",
            column=name,
            after=kind.value,
            severity=Severity.MEDIUM,
            message=f"Column '{name}' ({kind.value}) is new in the current dataset.",
        )
        for name, kind in after.items()
        if name not in before
    ]
    for name, kind in before.items():
        if name in after and after[name] is not kind and name not in untyped:
            widening = (kind, after[name]) in _WIDENING
            changes.append(
                SchemaChange(
                    kind="type_changed",
                    column=name,
                    before=kind.value,
                    after=after[name].value,
                    severity=Severity.LOW if widening else Severity.HIGH,
                    message=f"Column '{name}' changed from {kind.value} to {after[name].value}.",
                )
            )
    if not changes and list(before) != list(after):
        changes.append(
            SchemaChange(
                kind="reordered",
                column=None,
                severity=Severity.LOW,
                message="The columns are the same but their order changed.",
            )
        )
    return changes
