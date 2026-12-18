"""Poller inserts and the actions outbox (respx for the store)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import respx
from sqlalchemy import select

from app.core import security
from app.db.models import Action, Channel, Event, Override
from app.db.session import SessionLocal
from app.integrations.actions import MAX_ATTEMPTS, _record_crash, run_actions
from app.integrations.poller import poll_channels
from app.moderation.normalize import normalize

BASE = "http://store.test"
REVIEWS = f"{BASE}/wp-json/wc/v3/products/reviews"
CONFIG = {"base_url": BASE, "consumer_key": "ck_test", "consumer_secret": "cs_test"}


def make_channel(tenant, status: str = "active") -> object:
    with SessionLocal() as db:
        channel = Channel(
            tenant_id=tenant.tenant_id,
            type="woocommerce",
            name="shop",
            config_enc=security.encrypt_json(json.dumps(CONFIG)),
            status=status,
            poll_cursor={"after": "2026-01-01T00:00:00Z"},
        )
        db.add(channel)
        db.commit()
        db.refresh(channel)
        return channel


def review(index: int, text: str = "<p>Hang ok</p>") -> dict:
    return {
        "id": index,
        "product_id": 7,
        "reviewer": f"Shopper {index}",
        "reviewer_email": f"shopper{index}@example.com",
        "rating": 5,
        "review": text,
        "date_created_gmt": "2026-01-02T03:04:05",
    }


def test_poller_inserts_events_with_hashes_and_skips_duplicate_ids(tenant):
    make_channel(tenant)
    payload = [review(1, "<p>Hang <b>ok</b></p>"), review(2, "Goi 0901234567")]

    with respx.mock(assert_all_called=False) as mock:
        mock.get(url__startswith=REVIEWS).mock(return_value=httpx.Response(200, json=payload))
        mock.get(url__startswith=f"{BASE}/wp-json/wc/v3/products/7").mock(
            return_value=httpx.Response(200, json={"id": 7, "name": "Demo product"})
        )
        assert asyncio.run(poll_channels(SessionLocal)) == 2
        # A second pass (same ids from the store) adds nothing.
        assert asyncio.run(poll_channels(SessionLocal)) == 0

    with SessionLocal() as db:
        events = db.scalars(select(Event).order_by(Event.external_id)).all()
        assert [event.external_id for event in events] == ["1", "2"]
        first = events[0]
        assert first.text.startswith("<p>")  # raw HTML is stored; the cleaner runs later
        assert first.text_hash == normalize(first.text).text_hash
        assert normalize(first.text).model_text == "Hang ok"
        assert first.product_name == "Demo product"
        assert first.author_key and first.author_key != "shopper1@example.com"
        assert first.status == "queued"
        channel = db.scalar(
            select(Channel).where(
                Channel.tenant_id == tenant.tenant_id, Channel.type == "woocommerce"
            )
        )
        assert channel.last_polled_at is not None
        assert channel.last_error is None


def make_action(tenant, channel, *, kind: str = "hide") -> str:
    with SessionLocal() as db:
        event = Event(
            tenant_id=tenant.tenant_id,
            channel_id=channel.id,
            external_id="9001",
            text="Goi 0901234567",
            text_hash=normalize("Goi 0901234567").text_hash,
            norm_hash=normalize("Goi 0901234567").norm_hash,
            status="done",
            review_state="pending",
        )
        db.add(event)
        db.flush()
        action = Action(
            tenant_id=tenant.tenant_id,
            event_id=event.id,
            channel_id=channel.id,
            type=kind,
            status="pending",
            next_attempt_at=datetime.now(UTC) - timedelta(seconds=1),
        )
        db.add(action)
        db.commit()
        return str(event.id)


def state(action_type: str = "hide") -> tuple[str, datetime | None, str | None, str | None]:
    with SessionLocal() as db:
        action = db.scalar(select(Action).where(Action.type == action_type))
        event = db.get(Event, action.event_id) if action else None
        return (
            action.status if action else "",
            action.next_attempt_at if action else None,
            action.last_error if action else None,
            event.visibility if event else None,
        )


def test_hide_success_marks_action_done_and_hides_the_event(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)

    with respx.mock(assert_all_called=True) as mock:
        mock.put(f"{REVIEWS}/9001").mock(return_value=httpx.Response(200, json={"status": "hold"}))
        assert asyncio.run(run_actions(SessionLocal)) == 1

    status, _, error, visibility = state()
    assert status == "done"
    assert error is None
    assert visibility == "hidden"


def test_500_keeps_the_action_pending_with_a_backoff(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)
    before = datetime.now(UTC)

    with respx.mock(assert_all_called=True) as mock:
        mock.put(f"{REVIEWS}/9001").mock(return_value=httpx.Response(500, json={}))
        assert asyncio.run(run_actions(SessionLocal)) == 0

    status, next_attempt_at, error, visibility = state()
    assert status == "pending"
    assert error and "500" in error
    assert next_attempt_at is not None and next_attempt_at > before + timedelta(seconds=20)
    assert visibility == "visible"


def test_404_fails_the_action_permanently(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)

    with respx.mock(assert_all_called=True) as mock:
        mock.put(f"{REVIEWS}/9001").mock(return_value=httpx.Response(404, json={}))
        asyncio.run(run_actions(SessionLocal))

    status, _, error, visibility = state()
    assert status == "failed"
    assert error and "404" in error
    assert visibility == "visible"


def test_crash_marks_the_action_failed_after_the_last_attempt(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)
    with SessionLocal() as db:
        action = db.scalar(select(Action))
        action.attempts = MAX_ATTEMPTS
        action_id = action.id
        db.commit()

    _record_crash(SessionLocal, action_id, RuntimeError("boom"))

    status, _, error, visibility = state()
    assert status == "failed"
    assert error == "error: RuntimeError"
    assert visibility == "visible"


def test_crash_keeps_a_retry_before_the_last_attempt(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)
    with SessionLocal() as db:
        action = db.scalar(select(Action))
        action.attempts = 1
        action_id = action.id
        db.commit()

    _record_crash(SessionLocal, action_id, RuntimeError("boom"))

    status, _, error, _ = state()
    assert status == "pending"
    assert error == "error: RuntimeError"


def test_keep_override_cancels_a_pending_hide_without_calling_the_store(tenant):
    channel = make_channel(tenant)
    make_action(tenant, channel)
    with SessionLocal() as db:
        db.add(
            Override(
                tenant_id=tenant.tenant_id,
                norm_hash=normalize("Goi 0901234567").norm_hash,
                outcome="keep",
            )
        )
        db.commit()

    with respx.mock(assert_all_called=False):
        asyncio.run(run_actions(SessionLocal))

    status, _, error, visibility = state()
    assert status == "done"
    assert error == "cancelled by moderator keep"
    assert visibility == "visible"
