from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from ..models import Contract, Policy
from ..schemas import (
    AnalysisSummary,
    ContractIn,
    ContractOut,
    ContractVersionIn,
    ContractVersionOut,
    NamedUpdate,
    Page,
    PolicyIn,
    PolicyOut,
    PolicyVersionIn,
    PolicyVersionOut,
    RuleIn,
)  # fmt: skip
from ..security import Editor, Owner, SessionDep, Viewer
from ..services import documents
from ..services.analyses import list_analyses
from ..services.common import like, paginate
from .datasets import Limit, Offset

router = APIRouter()


def _active(kind: Any, workspace_id: uuid.UUID, search: str, archived: bool) -> Any:
    query = select(kind).where(kind.workspace_id == workspace_id).order_by(kind.created_at.desc())
    query = query.where(kind.archived_at.is_not(None) if archived else kind.archived_at.is_(None))
    return query.where(kind.name.ilike(like(search))) if search else query


# ---- contracts


@router.get("/contracts", tags=["Contracts"])
def list_contracts(
    caller: Viewer, session: SessionDep, search: str = "", archived: bool = False, limit: Limit = 50, offset: Offset = 0
) -> Page[ContractOut]:
    items, total = paginate(session, _active(Contract, caller.workspace_id, search, archived), limit, offset)
    return Page(items=[documents.contract_out(c) for c in items], total=total, limit=limit, offset=offset)


@router.post("/contracts", status_code=201, tags=["Contracts"])
def create_contract(body: ContractIn, caller: Editor, session: SessionDep) -> ContractOut:
    item = documents.create(
        session, caller, Contract, name=body.name, description=body.description, body=body.body, note=body.note
    )
    session.commit()
    return documents.contract_out(item)


@router.get("/contracts/{contract}", tags=["Contracts"])
def get_contract(contract: str, caller: Viewer, session: SessionDep) -> ContractOut:
    """``contract`` is an id or a name."""
    return documents.contract_out(documents.find(session, caller, Contract, contract))


@router.patch("/contracts/{contract_id}", tags=["Contracts"])
def rename_contract(contract_id: uuid.UUID, body: NamedUpdate, caller: Editor, session: SessionDep) -> ContractOut:
    item = documents.rename(session, caller, Contract, contract_id, body.name, body.description)
    session.commit()
    return documents.contract_out(item)


@router.delete("/contracts/{contract_id}", status_code=204, tags=["Contracts"])
def archive_contract(contract_id: uuid.UUID, caller: Editor, session: SessionDep) -> None:
    documents.archive(session, caller, Contract, contract_id)
    session.commit()


@router.get("/contracts/{contract_id}/versions", tags=["Contracts"])
def contract_versions(contract_id: uuid.UUID, caller: Viewer, session: SessionDep) -> list[ContractVersionOut]:
    item = documents.find(session, caller, Contract, contract_id)
    return [ContractVersionOut.model_validate(v) for v in item.versions]


@router.post("/contracts/{contract_id}/versions", status_code=201, tags=["Contracts"])
def save_contract(contract_id: uuid.UUID, body: ContractVersionIn, caller: Editor, session: SessionDep) -> ContractOut:
    """Save edited rules as a new version. Earlier versions never change."""
    item = documents.add_version(session, caller, Contract, contract_id, body.body, body.note)
    session.commit()
    return documents.contract_out(item)


@router.post("/contracts/{contract_id}/rules", status_code=201, tags=["Contracts"])
def add_rule(contract_id: uuid.UUID, body: RuleIn, caller: Editor, session: SessionDep) -> ContractOut:
    """Add one rule, or replace the rule with the same id, as a new version."""
    item = documents.add_rule(session, caller, contract_id, body.rule, body.note)
    session.commit()
    return documents.contract_out(item)


@router.post("/contracts/{contract_id}/restore", tags=["Contracts"])
def restore_contract(contract_id: uuid.UUID, caller: Editor, session: SessionDep) -> ContractOut:
    item = documents.restore(session, caller, Contract, contract_id)
    session.commit()
    return documents.contract_out(item)


@router.get("/contracts/{contract_id}/analyses", tags=["Contracts"])
def contract_history(
    contract_id: uuid.UUID, caller: Viewer, session: SessionDep, limit: Limit = 20, offset: Offset = 0
) -> Page[AnalysisSummary]:
    """Validation history: every analysis that used this contract."""
    documents.find(session, caller, Contract, contract_id)
    return list_analyses(session, caller, contract_id=contract_id, limit=limit, offset=offset)


# ---- policies


@router.get("/policies", tags=["Policies"])
def list_policies(
    caller: Viewer, session: SessionDep, search: str = "", archived: bool = False, limit: Limit = 50, offset: Offset = 0
) -> Page[PolicyOut]:
    items, total = paginate(session, _active(Policy, caller.workspace_id, search, archived), limit, offset)
    return Page(items=[documents.policy_out(p) for p in items], total=total, limit=limit, offset=offset)


@router.post("/policies", status_code=201, tags=["Policies"])
def create_policy(body: PolicyIn, caller: Editor, session: SessionDep) -> PolicyOut:
    item = documents.create(
        session, caller, Policy, name=body.name, description=body.description, body=body.body, note=body.note
    )
    if body.is_default:
        documents.set_default_policy(session, caller, item.id)
    session.commit()
    return documents.policy_out(item)


@router.get("/policies/{policy}", tags=["Policies"])
def get_policy(policy: str, caller: Viewer, session: SessionDep) -> PolicyOut:
    """``policy`` is an id or a name."""
    return documents.policy_out(documents.find(session, caller, Policy, policy))


@router.patch("/policies/{policy_id}", tags=["Policies"])
def rename_policy(policy_id: uuid.UUID, body: NamedUpdate, caller: Editor, session: SessionDep) -> PolicyOut:
    item = documents.rename(session, caller, Policy, policy_id, body.name, body.description)
    session.commit()
    return documents.policy_out(item)


@router.delete("/policies/{policy_id}", status_code=204, tags=["Policies"])
def archive_policy(policy_id: uuid.UUID, caller: Editor, session: SessionDep) -> None:
    documents.archive(session, caller, Policy, policy_id)
    session.commit()


@router.post("/policies/{policy_id}/restore", tags=["Policies"])
def restore_policy(policy_id: uuid.UUID, caller: Editor, session: SessionDep) -> PolicyOut:
    item = documents.restore(session, caller, Policy, policy_id)
    session.commit()
    return documents.policy_out(item)


@router.get("/policies/{policy_id}/versions", tags=["Policies"])
def policy_versions(policy_id: uuid.UUID, caller: Viewer, session: SessionDep) -> list[PolicyVersionOut]:
    item = documents.find(session, caller, Policy, policy_id)
    return [PolicyVersionOut.model_validate(v) for v in item.versions]


@router.post("/policies/{policy_id}/versions", status_code=201, tags=["Policies"])
def save_policy(policy_id: uuid.UUID, body: PolicyVersionIn, caller: Editor, session: SessionDep) -> PolicyOut:
    item = documents.add_version(session, caller, Policy, policy_id, body.body, body.note)
    session.commit()
    return documents.policy_out(item)


@router.post("/policies/{policy_id}/default", tags=["Policies"])
def make_default(policy_id: uuid.UUID, caller: Owner, session: SessionDep) -> PolicyOut:
    item = documents.set_default_policy(session, caller, policy_id)
    session.commit()
    return documents.policy_out(item)
