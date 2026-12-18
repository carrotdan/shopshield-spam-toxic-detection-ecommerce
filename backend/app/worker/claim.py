"""Claim queued events with FOR UPDATE SKIP LOCKED (docs/02 §Queue mechanics)."""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import AuditJob, Event

CLAIM_SQL = text(
    """
    UPDATE events
    SET status = 'processing', locked_at = now(), locked_by = :worker, attempts = attempts + 1
    WHERE id IN (
        SELECT id FROM events
        WHERE status = 'queued'
           OR (status = 'processing' AND locked_at < now() - interval '2 minutes')
        ORDER BY received_at
        FOR UPDATE SKIP LOCKED
        LIMIT :n
    )
    RETURNING id
    """
)


def claim_batch(db: Session, worker_id: str, limit: int) -> list[Event]:
    ids = db.execute(CLAIM_SQL, {"worker": worker_id, "n": limit}).scalars().all()
    db.commit()
    if not ids:
        return []
    return list(db.scalars(select(Event).where(Event.id.in_(ids)).order_by(Event.received_at)))


CLAIM_JOBS_SQL = text(
    """
    UPDATE audit_jobs
    SET status = 'processing'
    WHERE id IN (
        SELECT id FROM audit_jobs
        WHERE kind = :kind AND status = 'queued'
        ORDER BY created_at
        FOR UPDATE SKIP LOCKED
        LIMIT :n
    )
    RETURNING id
    """
)


def claim_jobs(db: Session, kind: str, limit: int) -> list[AuditJob]:
    ids = db.execute(CLAIM_JOBS_SQL, {"kind": kind, "n": limit}).scalars().all()
    db.commit()
    if not ids:
        return []
    return list(
        db.scalars(select(AuditJob).where(AuditJob.id.in_(ids)).order_by(AuditJob.created_at))
    )
