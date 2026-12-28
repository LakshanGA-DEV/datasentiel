"""Versioned documents: contracts and policies share the same life cycle.

Editing never changes a stored version. It adds a new one, so an old analysis
always points at the exact rules it used.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from datasentinel_engine.contracts import Contract as ContractBody
from datasentinel_engine.contracts import suggest_contract
from datasentinel_engine.contracts.models import MAX_RULES, Rule
from datasentinel_engine.gate import GatePolicy, canonical_hash
from datasentinel_engine.profiling import DatasetProfile
from datasentinel_engine.types import Model

from ..errors import ApiError, conflict, not_found
from ..models import Contract, ContractVersion, DatasetVersion, Policy, PolicyVersion, utcnow
from ..schemas import ContractOut, ContractVersionOut, PolicyOut, PolicyVersionOut
from ..security import Caller
from .common import as_uuid, audit

Document = Contract | Policy
_LABEL: dict[type, str] = {Contract: "contract", Policy: "policy"}


def contract_out(item: Contract) -> ContractOut:
    return ContractOut(
        id=item.id, name=item.name, description=item.description, created_at=item.created_at,
        archived_at=item.archived_at, version_count=len(item.versions),
        latest=ContractVersionOut.model_validate(item.versions[0]),
    )  # fmt: skip


def policy_out(item: Policy) -> PolicyOut:
    return PolicyOut(
        id=item.id, name=item.name, description=item.description, is_default=item.is_default,
        created_at=item.created_at, archived_at=item.archived_at, version_count=len(item.versions),
        latest=PolicyVersionOut.model_validate(item.versions[0]),
    )  # fmt: skip


def find[T: (Contract, Policy)](
    session: Session, caller: Caller, kind: type[T], key: str | uuid.UUID, *, lock: bool = False
) -> T:
    """Look up by id or, for active items, by name."""
    query = select(kind).where(kind.workspace_id == caller.workspace_id)
    identifier = key if isinstance(key, uuid.UUID) else as_uuid(key)
    if identifier is not None:
        query = query.where(kind.id == identifier)
    else:
        query = query.where(func.lower(kind.name) == str(key).lower(), kind.archived_at.is_(None))
    item = session.scalar(query.with_for_update() if lock else query)
    if item is None:
        raise not_found(f"{_LABEL[kind].capitalize()} '{key}'")
    return item


def _check_name(session: Session, caller: Caller, kind: Any, name: str, ignore: uuid.UUID | None = None) -> None:
    query = select(kind.id).where(
        kind.workspace_id == caller.workspace_id, func.lower(kind.name) == name.lower(), kind.archived_at.is_(None)
    )
    if session.scalar(query.where(kind.id != ignore) if ignore else query):
        raise conflict(f"A {_LABEL[kind]} named '{name}' already exists.")


def _version(item: Document, number: int, body: Model, note: str, caller: Caller) -> ContractVersion | PolicyVersion:
    data = body.model_dump(mode="json")
    values: dict[str, Any] = {
        "number": number, "body": data, "body_hash": canonical_hash(data), "note": note, "created_by": caller.user.id,
    }  # fmt: skip
    if isinstance(item, Contract):
        return ContractVersion(contract_id=item.id, **values)
    return PolicyVersion(policy_id=item.id, **values)


def create[T: (Contract, Policy)](
    session: Session, caller: Caller, kind: type[T], *, name: str, description: str, body: Model, note: str
) -> T:
    _check_name(session, caller, kind, name)
    item = kind(workspace_id=caller.workspace_id, name=name, description=description, created_by=caller.user.id)
    session.add(item)
    session.flush()
    session.add(_version(item, 1, body, note, caller))
    audit(session, caller, f"{_LABEL[kind]}.created", _LABEL[kind], item.id, f"Created {_LABEL[kind]} '{name}'.")
    session.flush()
    session.refresh(item)
    return item


def add_version[T: (Contract, Policy)](
    session: Session, caller: Caller, kind: type[T], key: uuid.UUID, body: Model, note: str
) -> T:
    # The row lock serialises concurrent edits, so version numbers never clash.
    item = find(session, caller, kind, key, lock=True)
    if item.archived_at:
        raise conflict(f"This {_LABEL[kind]} is archived.")
    latest = item.versions[0]
    if latest.body_hash == canonical_hash(body.model_dump(mode="json")):
        raise conflict(f"Nothing changed compared with version {latest.number}.")
    session.add(_version(item, latest.number + 1, body, note, caller))
    audit(
        session, caller, f"{_LABEL[kind]}.updated", _LABEL[kind], item.id,
        f"Saved version {latest.number + 1} of {_LABEL[kind]} '{item.name}'.",
    )  # fmt: skip
    session.flush()
    session.refresh(item)
    return item


def rename[T: (Contract, Policy)](
    session: Session, caller: Caller, kind: type[T], key: uuid.UUID, name: str | None, description: str | None
) -> T:
    item = find(session, caller, kind, key)
    if name is not None and name != item.name:
        _check_name(session, caller, kind, name, ignore=item.id)
        audit(session, caller, f"{_LABEL[kind]}.renamed", _LABEL[kind], item.id, f"Renamed '{item.name}' to '{name}'.")
        item.name = name
    if description is not None:
        item.description = description
    session.flush()
    return item


def archive(session: Session, caller: Caller, kind: Any, key: uuid.UUID) -> None:
    item = find(session, caller, kind, key)
    if isinstance(item, Policy) and item.is_default:
        raise conflict("The default policy cannot be archived. Choose another default first.")
    if item.archived_at is None:
        item.archived_at = utcnow()
        audit(session, caller, f"{_LABEL[kind]}.archived", _LABEL[kind], item.id, f"Archived '{item.name}'.")


def restore[T: (Contract, Policy)](session: Session, caller: Caller, kind: type[T], key: uuid.UUID) -> T:
    item = find(session, caller, kind, key)
    if item.archived_at is not None:
        _check_name(session, caller, kind, item.name)
        item.archived_at = None
        audit(session, caller, f"{_LABEL[kind]}.restored", _LABEL[kind], item.id, f"Restored '{item.name}'.")
        session.flush()
    return item


def add_rule(session: Session, caller: Caller, key: uuid.UUID, rule: Rule, note: str) -> Contract:
    """Append one rule, or replace the rule with the same id, as a new version."""
    item = find(session, caller, Contract, key, lock=True)
    body = ContractBody.model_validate(item.versions[0].body)
    rules = [rule if r.id == rule.id else r for r in body.rules]
    if rule.id not in {r.id for r in body.rules}:
        rules.append(rule)
    if len(rules) > MAX_RULES:
        raise conflict(f"A contract holds up to {MAX_RULES:,} rules.")
    return add_version(session, caller, Contract, key, ContractBody(rules=rules), note or f"Added rule {rule.id}")


def set_default_policy(session: Session, caller: Caller, key: uuid.UUID) -> Policy:
    item = find(session, caller, Policy, key)
    if item.archived_at:
        raise conflict("An archived policy cannot be the default.")
    current = default_policy(session, caller.workspace_id)
    if current is not None and current.id != item.id:
        current.is_default = False
        session.flush()
    item.is_default = True
    audit(session, caller, "policy.default", "policy", item.id, f"Made '{item.name}' the default policy.")
    session.flush()
    return item


def default_policy(session: Session, workspace_id: uuid.UUID) -> Policy | None:
    return session.scalar(select(Policy).where(Policy.workspace_id == workspace_id, Policy.is_default))


def seed_policies(session: Session, caller: Caller) -> None:
    """Every workspace starts with a balanced and a strict policy."""
    standard = create(
        session, caller, Policy, name="Standard release",
        description="Blocks critical contract violations and very low scores. Everything else is a warning.",
        body=GatePolicy(), note="Created with the workspace",
    )  # fmt: skip
    standard.is_default = True
    create(
        session, caller, Policy, name="Strict training gate",
        description="For data that retrains a production model. Significant drift and high-severity violations block.",
        body=GatePolicy.model_validate(
            {
                "min_score_block": 80, "min_score_warn": 95, "significant_drift": "block", "label_shift": "block",
                "missingness_drift": "block", "schema_change": "block", "no_contract": "block",
                "severity_actions": {"critical": "block", "high": "block", "medium": "warn", "low": "warn"},
            }
        ),
        note="Created with the workspace",
    )  # fmt: skip


def create_draft(session: Session, caller: Caller, version: DatasetVersion, name: str) -> Contract:
    if version.profile is None:
        raise ApiError(409, "not_ready", "The profile is not ready yet. Try again in a moment.")
    return create(
        session, caller, Contract, name=name,
        description=f"Drafted from {version.dataset.name} v{version.number}. Review the limits before relying on them.",
        body=suggest_contract(DatasetProfile.model_validate(version.profile)),
        note=f"Drafted from v{version.number}",
    )  # fmt: skip
