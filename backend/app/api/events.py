from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import AppError, not_found
from app.core.pagination import decode_cursor, encode_cursor
from app.core.ratelimit import TokenBucketLimiter
from app.db.models import Channel, Decision, Event, Feedback, Tenant
from app.db.session import get_db
from app.deps import ApiKeyPrincipal, Principal, get_api_key_principal, get_principal
from app.moderation.normalize import build_views, normalize

router = APIRouter(prefix="/v1/events", tags=["events"])

INGEST_LIMITER = TokenBucketLimiter(rate_per_second=100, burst=200)
MAX_BODY_BYTES = 64 * 1024


class ProductBody(BaseModel):
    id: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=500)


class AuthorBody(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)
    id: str | None = Field(default=None, max_length=320)


class IngestBody(BaseModel):
    channel: UUID | None = None
    external_id: str = Field(min_length=1, max_length=200)
    product: ProductBody | None = None
    author: AuthorBody | None = None
    rating: int | None = Field(default=None, ge=1, le=5)
    text: str | None = Field(default=None, max_length=5000)
    created_at: datetime | None = None


class BatchBody(BaseModel):
    events: list[IngestBody] = Field(min_length=1, max_length=100)


def ingestion_guard(
    request: Request, principal: ApiKeyPrincipal = Depends(get_api_key_principal)
) -> ApiKeyPrincipal:
    """Per-key token bucket plus the 64 KB per-event body limit (docs/05, docs/08)."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        raise AppError("validation_error", "Request body is larger than 64 KB", 413)
    wait = INGEST_LIMITER.check(str(principal.api_key_id))
    if wait is not None:
        raise AppError(
            "rate_limited",
            "Ingestion rate limit exceeded",
            429,
            headers={"Retry-After": str(max(1, int(wait + 0.999)))},
        )
    return principal


def _default_channel(db: Session, tenant: Tenant) -> Channel:
    channel = db.scalar(
        select(Channel)
        .where(Channel.tenant_id == tenant.id, Channel.type == "generic_api")
        .order_by(Channel.created_at)
        .limit(1)
    )
    if channel is None:
        channel = Channel(tenant_id=tenant.id, type="generic_api", name="default", status="active")
        db.add(channel)
        db.commit()
    return channel


def _resolve_channel(db: Session, tenant: Tenant, channel_id: UUID | None) -> Channel:
    if channel_id is None:
        return _default_channel(db, tenant)
    channel = db.scalar(
        select(Channel).where(Channel.id == channel_id, Channel.tenant_id == tenant.id)
    )
    if channel is None:
        raise not_found("Channel not found")
    return channel


def _find_existing(
    db: Session, tenant_id: UUID, channel_id: UUID, external_id: str
) -> Event | None:
    return db.scalar(
        select(Event).where(
            Event.tenant_id == tenant_id,
            Event.channel_id == channel_id,
            Event.external_id == external_id,
        )
    )


def _ingest(db: Session, tenant: Tenant, body: IngestBody) -> tuple[Event, bool]:
    """Insert one event. Returns `(event, created)`; a duplicate returns the stored row."""
    channel = _resolve_channel(db, tenant, body.channel)
    existing = _find_existing(db, tenant.id, channel.id, body.external_id)
    if existing is not None:
        return existing, False

    author = body.author
    views = normalize(body.text or "")
    event = Event(
        tenant_id=tenant.id,
        channel_id=channel.id,
        external_id=body.external_id,
        product_external_id=body.product.id if body.product else None,
        product_name=body.product.name if body.product else None,
        author_display=author.display_name if author else None,
        author_key=security.author_key(tenant.tenant_salt, author.id)
        if author and author.id
        else None,
        rating=body.rating,
        text=body.text,
        text_hash=views.text_hash if body.text else None,
        norm_hash=views.norm_hash if body.text else None,
        created_at_source=body.created_at,
        status="queued",
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = _find_existing(db, tenant.id, channel.id, body.external_id)
        if existing is None:
            raise
        return existing, False
    db.refresh(event)
    return event, True


@router.post("", status_code=202)
def ingest_event(
    body: IngestBody,
    response: Response,
    principal: ApiKeyPrincipal = Depends(ingestion_guard),
    db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise not_found("Tenant not found")
    event, created = _ingest(db, tenant, body)
    if not created:
        response.status_code = 200
    return {"event_id": str(event.id), "status": event.status}


@router.post("/batch", status_code=202)
def ingest_batch(
    body: BatchBody,
    principal: ApiKeyPrincipal = Depends(ingestion_guard),
    db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise not_found("Tenant not found")
    results = []
    for index, item in enumerate(body.events):
        event, created = _ingest(db, tenant, item)
        results.append(
            {
                "index": index,
                "event_id": str(event.id),
                "status": event.status,
                "created": created,
            }
        )
    return {"results": results, "count": len(results)}


def _decision_out(decision: Decision, full: bool) -> dict:
    payload = {
        "id": str(decision.id),
        "decision": decision.decision,
        "labels": decision.labels or [],
        "p_toxic": decision.p_toxic,
        "p_spam": decision.p_spam,
        "layer": decision.layer,
        "reasons": decision.reasons or [],
        "policy_version": decision.policy_version,
        "model_version": decision.model_version,
        "latency_ms": decision.latency_ms,
        "shadow": decision.shadow,
        "created_at": decision.created_at.isoformat(),
    }
    if full:
        payload["evidence"] = decision.evidence or {}
        payload["thresholds"] = decision.thresholds or {}
        payload["explain"] = decision.explain or []
    return payload


@router.get("")
def list_events(
    response: Response,
    decision: str | None = None,
    label: str | None = None,
    layer: str | None = None,
    review_state: str | None = None,
    visibility: str | None = None,
    channel_id: UUID | None = None,
    product_id: str | None = None,
    q: str | None = None,
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = None,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> dict:
    if principal.tenant_id is None:
        raise not_found("Event not found")

    current_decision = (
        select(Decision.decision)
        .where(Decision.event_id == Event.id)
        .order_by(Decision.created_at.desc())
        .limit(1)
        .correlate(Event)
        .scalar_subquery()
    )
    current_layer = (
        select(Decision.layer)
        .where(Decision.event_id == Event.id)
        .order_by(Decision.created_at.desc())
        .limit(1)
        .correlate(Event)
        .scalar_subquery()
    )

    statement = select(Event).where(Event.tenant_id == principal.tenant_id)
    if decision:
        statement = statement.where(current_decision == decision)
    if layer:
        statement = statement.where(current_layer == layer)
    if label:
        statement = statement.where(
            exists(
                select(Decision.id).where(
                    Decision.event_id == Event.id,
                    Decision.tenant_id == principal.tenant_id,
                    Decision.labels.contains([label]),
                )
            )
        )
    if review_state:
        statement = statement.where(Event.review_state == review_state)
    if visibility:
        statement = statement.where(Event.visibility == visibility)
    if channel_id:
        statement = statement.where(Event.channel_id == channel_id)
    if product_id:
        statement = statement.where(Event.product_external_id == product_id)
    if q:
        statement = statement.where(Event.text.ilike(f"%{q}%"))
    if from_:
        statement = statement.where(Event.received_at >= from_)
    if to:
        statement = statement.where(Event.received_at <= to)
    if cursor:
        received_at, event_id, _ = decode_cursor(cursor)
        statement = statement.where(
            or_(
                Event.received_at < received_at,
                and_(Event.received_at == received_at, Event.id < event_id),
            )
        )

    rows = list(
        db.scalars(statement.order_by(Event.received_at.desc(), Event.id.desc()).limit(limit + 1))
    )
    has_more = len(rows) > limit
    rows = rows[:limit]

    newest: dict[UUID, Decision] = {}
    if rows:
        for row in db.scalars(
            select(Decision)
            .where(Decision.event_id.in_([item.id for item in rows]))
            .order_by(Decision.event_id, Decision.created_at.desc())
        ):
            newest.setdefault(row.event_id, row)

    next_cursor = encode_cursor(rows[-1].received_at, rows[-1].id) if has_more and rows else None
    del response
    return {
        "items": [
            {
                "id": str(row.id),
                "external_id": row.external_id,
                "channel_id": str(row.channel_id),
                "product": {"id": row.product_external_id, "name": row.product_name},
                "author_display": row.author_display,
                "rating": row.rating,
                "text": row.text,
                "visibility": row.visibility,
                "review_state": row.review_state,
                "status": row.status,
                "received_at": row.received_at.isoformat(),
                "decision": _decision_out(newest[row.id], full=False) if row.id in newest else None,
            }
            for row in rows
        ],
        "next_cursor": next_cursor,
    }


@router.get("/{event_id}")
def get_event(
    event_id: UUID,
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> dict:
    event = db.scalar(
        select(Event).where(Event.id == event_id, Event.tenant_id == principal.tenant_id)
    )
    if event is None or principal.tenant_id is None:
        raise not_found("Event not found")

    decisions = db.scalars(
        select(Decision)
        .where(Decision.event_id == event.id, Decision.tenant_id == principal.tenant_id)
        .order_by(Decision.created_at.desc())
    ).all()
    feedback = db.scalars(
        select(Feedback)
        .where(Feedback.event_id == event.id, Feedback.tenant_id == principal.tenant_id)
        .order_by(Feedback.created_at.desc())
    ).all()

    return {
        "id": str(event.id),
        "channel_id": str(event.channel_id),
        "external_id": event.external_id,
        "product": {"id": event.product_external_id, "name": event.product_name},
        "author_display": event.author_display,
        "rating": event.rating,
        "text": event.text,
        "model_text": build_views(event.text or "").model_text,
        "visibility": event.visibility,
        "review_state": event.review_state,
        "status": event.status,
        "created_at_source": event.created_at_source.isoformat()
        if event.created_at_source
        else None,
        "received_at": event.received_at.isoformat(),
        "decision": _decision_out(decisions[0], full=True) if decisions else None,
        "decisions": [_decision_out(d, full=False) for d in decisions],
        "feedback": [
            {
                "id": str(row.id),
                "action": row.action,
                "human_toxic": row.human_toxic,
                "human_spam": row.human_spam,
                "neg_legit": row.neg_legit,
                "note": row.note,
                "created_at": row.created_at.isoformat(),
            }
            for row in feedback
        ],
    }
