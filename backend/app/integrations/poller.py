"""Polling loop: pull new reviews from polling channels into `events` (docs/06 §Poller)."""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.core import security
from app.db.models import Channel, Event, Tenant
from app.integrations.base import channel_context, get_adapter, has_polling
from app.moderation.normalize import normalize

logger = logging.getLogger("shopshield.poller")

MAX_CONSECUTIVE_FAILURES = 5

# In-memory per-channel failure counter; resets when the worker restarts.
_failures: dict[str, int] = {}


def _insert_items(db: Session, channel, tenant: Tenant, items) -> int:
    inserted = 0
    for item in items:
        views = normalize(item.text or "")
        statement = (
            pg_insert(Event)
            .values(
                tenant_id=channel.tenant_id,
                channel_id=channel.id,
                external_id=item.external_id,
                product_external_id=item.product_id,
                product_name=item.product_name,
                author_display=item.author_display,
                author_key=security.author_key(
                    tenant.tenant_salt, item.author_ref or item.author_display or ""
                )
                if (item.author_ref or item.author_display)
                else None,
                rating=item.rating,
                text=item.text,
                text_hash=views.text_hash or None,
                norm_hash=views.norm_hash or None,
                created_at_source=item.created_at,
                status="queued",
            )
            .on_conflict_do_nothing(constraint="uq_events_tenant_channel_ext")
            .returning(Event.id)
        )
        inserted += len(db.execute(statement).scalars().all())
    return inserted


def _record_success(db: Session, channel: Channel, cursor: dict) -> None:
    channel.poll_cursor = cursor
    channel.last_polled_at = datetime.now(UTC)
    channel.last_error = None
    _failures.pop(str(channel.id), None)
    db.commit()


def _record_failure(db: Session, channel: Channel, error: str) -> None:
    count = _failures.get(str(channel.id), 0) + 1
    _failures[str(channel.id)] = count
    channel.last_error = error
    if count >= MAX_CONSECUTIVE_FAILURES:
        channel.status = "error"
        logger.warning("channel %s paused after %s poll failures", channel.id, count)
    db.commit()


async def poll_channels(session_factory: sessionmaker) -> int:
    """One polling pass over all active polling channels. Returns the number of new events."""
    with session_factory() as db:
        channels = db.scalars(select(Channel).where(Channel.status == "active")).all()
        pending = [channel_context(channel) for channel in channels if has_polling(channel.type)]

    inserted = 0
    for context in pending:
        adapter = get_adapter(context.type)
        with session_factory() as db:
            channel = db.get(Channel, context.id)
            tenant = db.get(Tenant, context.tenant_id) if channel else None
            if channel is None or tenant is None:
                continue
            try:
                items, cursor = await adapter.fetch_new(context)
            except Exception as exc:
                _record_failure(db, channel, type(exc).__name__)
                continue
            try:
                inserted += _insert_items(db, channel, tenant, items)
                _record_success(db, channel, cursor)
            except Exception as exc:
                db.rollback()
                _record_failure(db, channel, type(exc).__name__)
    return inserted
