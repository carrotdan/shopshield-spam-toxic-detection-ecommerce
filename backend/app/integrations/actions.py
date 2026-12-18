"""Actions outbox executor (docs/06 §Actions executor).

`hide` and `restore` only. Failures back off 30 s, 2 min, 10 min, 1 h, 6 h, then `failed`.
A moderator `keep` override cancels a pending hide before it reaches the store.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.db.models import Action, Channel, Event, Override
from app.integrations.base import channel_context, get_adapter

logger = logging.getLogger("shopshield.actions")

BACKOFF_SECONDS = [30, 120, 600, 3600, 21600]
MAX_ATTEMPTS = len(BACKOFF_SECONDS)

CLAIM_SQL = text(
    """
    UPDATE actions
    SET attempts = attempts + 1,
        next_attempt_at = now() + make_interval(
            secs => (ARRAY[30, 120, 600, 3600, 21600])[LEAST(attempts + 1, 5)]
        )
    WHERE id IN (
        SELECT id FROM actions
        WHERE status = 'pending' AND (next_attempt_at IS NULL OR next_attempt_at <= now())
        ORDER BY created_at
        FOR UPDATE SKIP LOCKED
        LIMIT :n
    )
    RETURNING id
    """
)


def _override_keeps(db, event: Event) -> bool:
    if not event.norm_hash:
        return False
    override = db.scalar(
        select(Override).where(
            Override.tenant_id == event.tenant_id, Override.norm_hash == event.norm_hash
        )
    )
    return override is not None and override.outcome == "keep"


async def _execute(session_factory: sessionmaker, action_id) -> bool:
    with session_factory() as db:
        action = db.get(Action, action_id)
        if action is None:
            return False
        event = db.get(Event, action.event_id)
        channel = db.get(Channel, action.channel_id)
        if event is None or channel is None:
            action.status = "failed"
            action.last_error = "event or channel is gone"
            db.commit()
            return False

        if action.type == "hide" and _override_keeps(db, event):
            action.status = "done"
            action.done_at = datetime.now(UTC)
            action.last_error = "cancelled by moderator keep"
            db.commit()
            logger.info("hide cancelled by override for event %s", event.id)
            return False

        context = channel_context(channel)
        adapter = get_adapter(channel.type)
        if action.type == "hide":
            result = await adapter.hide(context, event)
        else:
            result = await adapter.restore(context, event)

        if result.ok:
            action.status = "done"
            action.done_at = datetime.now(UTC)
            action.last_error = None
            event.visibility = "hidden" if action.type == "hide" else "visible"
            db.commit()
            return True

        if result.retryable and action.attempts < MAX_ATTEMPTS:
            action.last_error = result.detail
            db.commit()
            logger.warning(
                "action %s retryable failure (attempt %s): %s",
                action.id,
                action.attempts,
                result.detail,
            )
            return False

        action.status = "failed"
        action.last_error = result.detail
        db.commit()
        logger.warning("action %s failed permanently: %s", action.id, result.detail)
        return False


def _record_crash(session_factory: sessionmaker, action_id, exc: Exception) -> None:
    """Keep the retry on transient crashes, mark the action failed after the last attempt."""
    with session_factory() as db:
        action = db.get(Action, action_id)
        if action is None or action.status != "pending":
            return
        action.last_error = f"error: {type(exc).__name__}"
        if action.attempts >= MAX_ATTEMPTS:
            action.status = "failed"
        db.commit()


async def run_actions(session_factory: sessionmaker, limit: int = 10) -> int:
    """Claim due actions and execute them. Returns the number of successful actions."""
    with session_factory() as db:
        ids = db.execute(CLAIM_SQL, {"n": limit}).scalars().all()
        db.commit()
    done = 0
    for action_id in ids:
        try:
            if await _execute(session_factory, action_id):
                done += 1
        except Exception as exc:
            logger.warning("action %s crashed: %s", action_id, type(exc).__name__)
            try:
                _record_crash(session_factory, action_id, exc)
            except Exception as record_exc:
                logger.warning(
                    "action %s crash not recorded: %s", action_id, type(record_exc).__name__
                )
    return done
