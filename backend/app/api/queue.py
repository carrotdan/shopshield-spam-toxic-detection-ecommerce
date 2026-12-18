"""Review queue, bulk actions and moderator feedback transitions (docs/05)."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.errors import conflict, not_found
from app.core.pagination import decode_cursor, encode_cursor
from app.db.models import Action, Decision, Event, Feedback, Override, SpamSignature
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.moderation.dedup import simhash_bands

router = APIRouter(prefix="/v1", tags=["queue"])


class FeedbackBody(BaseModel):
    action: str = Field(pattern="^(keep|hide|restore|confirm)$")
    human_toxic: bool | None = None
    human_spam: bool | None = None
    neg_legit: bool | None = None
    note: str | None = Field(default=None, max_length=1000)


class BulkBody(BaseModel):
    event_ids: list[UUID] = Field(min_length=1, max_length=100)
    action: str = Field(pattern="^(keep|hide|restore|confirm)$")
    human_toxic: bool | None = None
    human_spam: bool | None = None
    neg_legit: bool | None = None


def _current_decision(db: Session, tenant_id, event_id):
    return db.scalar(
        select(Decision)
        .where(Decision.event_id == event_id, Decision.tenant_id == tenant_id)
        .order_by(Decision.created_at.desc())
        .limit(1)
    )


def _decision_summary(decision: Decision | None) -> dict | None:
    if decision is None:
        return None
    return {
        "decision": decision.decision,
        "labels": decision.labels or [],
        "p_toxic": decision.p_toxic,
        "p_spam": decision.p_spam,
        "layer": decision.layer,
        "reasons": decision.reasons or [],
        "explain": decision.explain or [],
        "thresholds": decision.thresholds or {},
        "policy_version": decision.policy_version,
        "model_version": decision.model_version,
        "latency_ms": decision.latency_ms,
        "created_at": decision.created_at.isoformat(),
    }


def _queue_item(event: Event, decision: Decision | None) -> dict:
    return {
        "id": str(event.id),
        "external_id": event.external_id,
        "product": {"id": event.product_external_id, "name": event.product_name},
        "author_display": event.author_display,
        "rating": event.rating,
        "text": event.text,
        "visibility": event.visibility,
        "review_state": event.review_state,
        "received_at": event.received_at.isoformat(),
        "decision": _decision_summary(decision),
    }


def _decisions_for(db: Session, tenant_id, event_ids: list[UUID]) -> dict[UUID, Decision]:
    if not event_ids:
        return {}
    rows = db.scalars(
        select(Decision)
        .where(Decision.tenant_id == tenant_id, Decision.event_id.in_(event_ids))
        .order_by(Decision.event_id, Decision.created_at.desc())
    ).all()
    newest: dict[UUID, Decision] = {}
    for row in rows:
        newest.setdefault(row.event_id, row)
    return newest


def _upgrade_signature(db: Session, tenant_id, event: Event) -> None:
    """Promote (or create) the moderator-confirmed signature for this event."""
    existing = db.scalar(
        select(SpamSignature).where(
            SpamSignature.tenant_id == tenant_id, SpamSignature.event_id == event.id
        )
    )
    if existing is not None:
        existing.source = "moderator_confirmed"
        existing.revoked_at = None
        return
    bands = simhash_bands(event.text or "")
    if bands is None:
        return
    db.add(
        SpamSignature(
            tenant_id=tenant_id,
            event_id=event.id,
            simhash=bands["simhash"],
            band0=bands["band0"],
            band1=bands["band1"],
            band2=bands["band2"],
            band3=bands["band3"],
            source="moderator_confirmed",
        )
    )


def _revoke_signatures(db: Session, tenant_id, event_id: UUID) -> None:
    rows = db.scalars(
        select(SpamSignature).where(
            SpamSignature.tenant_id == tenant_id,
            SpamSignature.event_id == event_id,
            SpamSignature.revoked_at.is_(None),
        )
    ).all()
    now = datetime.now(UTC)
    for row in rows:
        row.revoked_at = now


def _upsert_override(
    db: Session, tenant_id, event: Event, outcome: str, label: str | None, user_id
) -> None:
    if not event.norm_hash:
        return
    statement = (
        pg_insert(Override)
        .values(
            tenant_id=tenant_id,
            norm_hash=event.norm_hash,
            outcome=outcome,
            label=label,
            user_id=user_id,
        )
        .on_conflict_do_update(
            constraint="uq_overrides_tenant_norm",
            set_={
                "outcome": outcome,
                "label": label,
                "user_id": user_id,
                "created_at": func.now(),
            },
        )
    )
    db.execute(statement)


def _transition(
    db: Session,
    principal: Principal,
    event: Event,
    body: FeedbackBody | BulkBody,
) -> dict:
    decision = _current_decision(db, principal.tenant_id, event.id)
    decision_name = decision.decision if decision else None
    action = body.action

    allowed = {
        "keep": event.review_state == "pending" and decision_name == "REVIEW",
        "hide": event.review_state == "pending" and decision_name == "REVIEW",
        "restore": event.visibility == "hidden",
        "confirm": event.visibility == "hidden",
    }
    if not allowed[action]:
        raise conflict(
            f"Cannot {action} an item with decision {decision_name} "
            f"and visibility {event.visibility}"
        )

    label = None
    if body.human_spam:
        label = "spam"
    elif body.human_toxic:
        label = "toxic"
    elif decision and decision.labels:
        label = decision.labels[0]

    feedback = Feedback(
        tenant_id=principal.tenant_id,
        event_id=event.id,
        user_id=principal.user_id,
        action=action,
        human_toxic=body.human_toxic,
        human_spam=body.human_spam,
        neg_legit=body.neg_legit,
        note=getattr(body, "note", None),
    )
    db.add(feedback)
    db.flush()

    created_action = None
    if action in ("keep", "restore"):
        event.review_state = "resolved"
        _upsert_override(db, principal.tenant_id, event, "keep", None, principal.user_id)
        _revoke_signatures(db, principal.tenant_id, event.id)
    elif action == "hide":
        event.review_state = "resolved"
        _upsert_override(db, principal.tenant_id, event, "hide", label, principal.user_id)
        _upgrade_signature(db, principal.tenant_id, event)
    else:  # confirm
        event.review_state = "resolved"
        _upsert_override(db, principal.tenant_id, event, "hide", label, principal.user_id)
        _upgrade_signature(db, principal.tenant_id, event)

    if action in ("hide", "restore") and not (decision and decision.shadow):
        created_action = Action(
            tenant_id=principal.tenant_id,
            event_id=event.id,
            channel_id=event.channel_id,
            type=action,
            status="pending",
            next_attempt_at=datetime.now(UTC),
        )
        db.add(created_action)
        db.flush()

    db.commit()
    db.refresh(event)
    return {
        "event_id": str(event.id),
        "review_state": event.review_state,
        "visibility": event.visibility,
        "action": (
            {
                "id": str(created_action.id),
                "type": created_action.type,
                "status": created_action.status,
            }
            if created_action
            else None
        ),
        "override": {
            "outcome": "keep" if action in ("keep", "restore") else "hide",
            "label": label,
        },
        "feedback_id": str(feedback.id),
    }


@router.get("/queue")
def get_queue(
    tab: str = Query(default="review", pattern="^(review|hidden)$"),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    statement = select(Event).where(Event.tenant_id == principal.tenant_id)
    rank = None
    if tab == "review":
        pending_decision = (
            select(Decision.decision)
            .where(Decision.event_id == Event.id)
            .order_by(Decision.created_at.desc())
            .limit(1)
            .correlate(Event)
            .scalar_subquery()
        )
        statement = statement.where(
            Event.review_state == "pending", pending_decision == literal("REVIEW")
        )
    else:
        statement = statement.where(Event.visibility == "hidden")
        # Auto-hidden items still waiting for a spot-check come before the resolved ones.
        rank = case((Event.review_state == "pending", 0), else_=1)

    if cursor:
        received_at, event_id, cursor_rank = decode_cursor(cursor)
        if rank is None:
            statement = statement.where(
                or_(
                    Event.received_at < received_at,
                    and_(Event.received_at == received_at, Event.id < event_id),
                )
            )
        else:
            cursor_rank = 0 if cursor_rank is None else cursor_rank
            statement = statement.where(
                or_(
                    rank > cursor_rank,
                    and_(
                        rank == cursor_rank,
                        or_(
                            Event.received_at < received_at,
                            and_(Event.received_at == received_at, Event.id < event_id),
                        ),
                    ),
                )
            )

    order_by = [Event.received_at.desc(), Event.id.desc()]
    if rank is not None:
        order_by.insert(0, rank.asc())
    statement = statement.order_by(*order_by).limit(limit + 1)

    rows = list(db.scalars(statement).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    decisions = _decisions_for(db, principal.tenant_id, [row.id for row in rows])
    next_cursor = None
    if has_more and rows:
        last = rows[-1]
        last_rank = None
        if rank is not None:
            last_rank = 0 if last.review_state == "pending" else 1
        next_cursor = encode_cursor(last.received_at, last.id, last_rank)
    return {
        "items": [_queue_item(row, decisions.get(row.id)) for row in rows],
        "next_cursor": next_cursor,
    }


@router.post("/events/{event_id}/feedback")
def submit_feedback(
    event_id: UUID,
    body: FeedbackBody,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    event = db.scalar(
        select(Event).where(Event.id == event_id, Event.tenant_id == principal.tenant_id)
    )
    if event is None:
        raise not_found("Event not found")
    return _transition(db, principal, event, body)


@router.post("/queue/bulk")
def bulk_action(
    body: BulkBody,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    results = []
    for event_id in body.event_ids:
        event = db.scalar(
            select(Event).where(Event.id == event_id, Event.tenant_id == principal.tenant_id)
        )
        if event is None:
            results.append(
                {
                    "event_id": str(event_id),
                    "ok": False,
                    "error": {"code": "not_found", "message": "Event not found"},
                }
            )
            continue
        try:
            result = _transition(db, principal, event, body)
            results.append({"event_id": str(event_id), "ok": True, **result})
        except Exception as exc:
            db.rollback()
            code = getattr(exc, "code", "conflict")
            results.append(
                {
                    "event_id": str(event_id),
                    "ok": False,
                    "error": {"code": code, "message": getattr(exc, "message", "failed")},
                }
            )
    return {"results": results, "count": len(results)}
