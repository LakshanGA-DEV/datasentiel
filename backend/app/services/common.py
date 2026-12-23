from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from ..models import AuditEvent
from ..security import Caller


def audit(
    session: Session, caller: Caller, action: str, object_type: str, object_id: uuid.UUID | None, summary: str
) -> None:
    """Record who did what. Added to the caller's transaction."""
    session.add(
        AuditEvent(
            workspace_id=caller.workspace_id,
            actor_id=caller.user.id,
            actor=caller.label[:254],
            action=action,
            object_type=object_type,
            object_id=str(object_id) if object_id else None,
            summary=summary[:400],
        )
    )


def paginate(session: Session, query: Select[Any], limit: int, offset: int) -> tuple[list[Any], int]:
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    return list(session.scalars(query.limit(limit).offset(offset)).unique()), total


def like(text: str) -> str:
    """Escape LIKE wildcards in user input and match it anywhere."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def as_uuid(text: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(text)
    except ValueError:
        return None
