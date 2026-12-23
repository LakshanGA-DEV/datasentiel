"""Lineage graph of one dataset, built from stored relationships only."""

from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..errors import not_found
from ..models import Analysis, AnalysisKind, Dataset, DatasetVersion, LineageLink
from ..schemas import LineageEdge, LineageNode, LineageOut, LinkIn
from ..security import Caller
from .analyses import WITH_NAMES
from .common import audit


def _version_node(version: DatasetVersion, dataset: Dataset) -> LineageNode:
    own = version.dataset_id == dataset.id
    return LineageNode(
        id=str(version.id), type="version",
        label=f"v{version.number}" if own else f"{version.dataset.name} v{version.number}",
        detail=f"{version.row_count:,} rows · {version.column_count} columns", created_at=version.created_at,
        data={
            "dataset_id": str(version.dataset_id), "number": version.number, "filename": version.filename,
            "sha256": version.sha256, "schema_fingerprint": version.schema_fingerprint, "note": version.note,
            "external": not own, "is_baseline": dataset.baseline_version_id == version.id,
        },
    )  # fmt: skip


def build(session: Session, dataset: Dataset) -> LineageOut:
    versions = {v.id: v for v in dataset.versions}
    nodes: dict[str, LineageNode] = {str(v.id): _version_node(v, dataset) for v in versions.values()}
    edges: list[LineageEdge] = []
    for v in versions.values():
        if v.parent_version_id:
            edges.append(LineageEdge(source=str(v.parent_version_id), target=str(v.id), relation="next version"))
        if v.source:
            key = f"source:{v.source}"
            nodes.setdefault(
                key, LineageNode(id=key, type="source", label=v.source, detail="Declared at upload", created_at=v.created_at)
            )  # fmt: skip
            edges.append(LineageEdge(source=key, target=str(v.id), relation="uploaded from"))

    analyses = session.scalars(
        select(Analysis)
        .where(
            or_(Analysis.dataset_version_id.in_(versions), Analysis.reference_version_id.in_(versions)),
            Analysis.kind != AnalysisKind.PROFILE,
        )
        .options(*WITH_NAMES)
        .order_by(Analysis.created_at.desc())
        .limit(200)
    ).unique()
    for a in analyses:
        for related in (a.version, a.reference):
            if related and str(related.id) not in nodes:
                nodes[str(related.id)] = _version_node(related, dataset)
        contract, policy = a.contract_version, a.policy_version
        nodes[str(a.id)] = LineageNode(
            id=str(a.id), type="analysis", label=f"{a.kind.capitalize()} analysis",
            detail=f"Score {a.quality_score:.1f}" if a.quality_score is not None else a.status,
            status=a.decision or a.status, created_at=a.created_at,
            data={
                "contract": f"{contract.contract.name} v{contract.number}" if contract else None,
                "policy": f"{policy.policy.name} v{policy.number}" if policy else None,
                "decision_hash": a.decision_hash, "engine_version": a.engine_version,
            },
        )  # fmt: skip
        edges.append(LineageEdge(source=str(a.dataset_version_id), target=str(a.id), relation="analysed in"))
        if a.reference_version_id:
            edges.append(LineageEdge(source=str(a.reference_version_id), target=str(a.id), relation="reference for"))

    for link in session.scalars(select(LineageLink).where(LineageLink.dataset_version_id.in_(versions))):
        nodes[str(link.id)] = LineageNode(
            id=str(link.id), type=link.kind, label=link.name, detail=link.uri or link.kind,
            created_at=link.created_at, data={"uri": link.uri, "note": link.note, "removable": True},
        )  # fmt: skip
        version = str(link.dataset_version_id)
        if link.kind in ("source", "transformation"):
            edges.append(LineageEdge(source=str(link.id), target=version, relation="produced"))
        else:
            edges.append(LineageEdge(source=version, target=str(link.id), relation="used by"))
    return LineageOut(dataset_id=dataset.id, nodes=list(nodes.values()), edges=edges)


def add_link(session: Session, caller: Caller, version: DatasetVersion, body: LinkIn) -> LineageLink:
    link = LineageLink(dataset_version_id=version.id, created_by=caller.user.id, **body.model_dump())
    session.add(link)
    audit(
        session, caller, "lineage.linked", "dataset", version.dataset_id,
        f"Linked {body.kind} '{body.name}' to '{version.dataset.name}' v{version.number}.",
    )  # fmt: skip
    session.flush()
    return link


def remove_link(session: Session, caller: Caller, link_id: uuid.UUID) -> None:
    link = session.scalar(
        select(LineageLink)
        .join(DatasetVersion, LineageLink.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .where(LineageLink.id == link_id, Dataset.workspace_id == caller.workspace_id)
    )
    if link is None:
        raise not_found("Link")
    audit(session, caller, "lineage.unlinked", "dataset", None, f"Removed {link.kind} link '{link.name}'.")
    session.delete(link)
