"""The append-only audit log (writes only; the database refuses updates and deletes)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEntry

# What the worker's agents sign as.
SYSTEM_ACTOR, SYSTEM_ROLE = "worker", "system"


def record(
    session: Session,
    action: str,
    *,
    actor: str,
    role: str,
    target_type: str,
    target_id: uuid.UUID | str,
    review_id: uuid.UUID | None = None,
    model: str | None = None,
    prompt_version: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEntry:
    """Add an entry in the caller's transaction, so it commits with the action it describes."""
    entry = AuditEntry(
        action=action,
        actor=actor,
        role=role,
        target_type=target_type,
        target_id=str(target_id),
        review_id=review_id,
        model=model,
        prompt_version=prompt_version,
        details=details or {},
    )
    session.add(entry)
    return entry


def for_review(session: Session, review_id: uuid.UUID) -> list[AuditEntry]:
    return list(
        session.scalars(select(AuditEntry).where(AuditEntry.review_id == review_id).order_by(AuditEntry.at))
    )
