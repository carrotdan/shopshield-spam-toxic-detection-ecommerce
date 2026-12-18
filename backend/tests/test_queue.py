"""Feedback transitions, queue lists and bulk actions (docs/05 §Feedback transitions)."""

from sqlalchemy import select

from app.db.models import Action, Event, Override, SpamSignature
from app.db.session import SessionLocal
from app.ml.backend import Scores
from app.ml.dummy_backend import DummyBackend, FixedScoresBackend
from app.moderation.normalize import normalize
from app.moderation.pipeline import process_batch
from tests.conftest import bearer

REVIEW_TEXT = "Hang binh thuong nhung co ve khong on"
SPAM_TEXT = "Mua ngay, goi 0901234567 de dat hang"
LONG_SPAM = "Mua ngay gia cuc re, goi 0901234567 de dat hang nhanh nhe moi nguoi oi"


def run_pipeline(backend, limit: int = 32) -> int:
    return process_batch(SessionLocal, backend, "test-worker", limit)


def ingest(client, tenant, text: str, external_id: str) -> str:
    response = client.post(
        "/v1/events",
        headers=bearer(tenant.api_key),
        json={
            "external_id": external_id,
            "text": text,
            "rating": 5,
            "product": {"id": "1", "name": "Case"},
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["event_id"]


def review_event(client, tenant, external_id: str = "r1") -> str:
    event_id = ingest(client, tenant, REVIEW_TEXT, external_id)
    backend = FixedScoresBackend({normalize(REVIEW_TEXT).model_text: Scores(0.7, 0.05)})
    run_pipeline(backend)
    return event_id


def hidden_event(client, tenant, external_id: str = "h1") -> str:
    event_id = ingest(client, tenant, SPAM_TEXT, external_id)
    run_pipeline(DummyBackend())
    return event_id


def feedback(client, token, event_id: str, action: str, **extra):
    return client.post(
        f"/v1/events/{event_id}/feedback",
        headers=bearer(token),
        json={"action": action, **extra},
    )


def state(event_id: str):
    with SessionLocal() as db:
        event = db.get(Event, event_id)
        actions = db.scalars(select(Action).where(Action.event_id == event.id)).all()
        override = db.scalar(
            select(Override).where(
                Override.tenant_id == event.tenant_id, Override.norm_hash == event.norm_hash
            )
        )
        signature = db.scalar(select(SpamSignature).where(SpamSignature.event_id == event.id))
        return event, actions, override, signature


def test_keep_resolves_and_sets_a_keep_override(client, tenant, login):
    event_id = review_event(client, tenant)
    token = login(tenant.moderator.email)

    response = feedback(client, token, event_id, "keep", human_toxic=False, neg_legit=True)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["review_state"] == "resolved"
    assert body["override"]["outcome"] == "keep"
    assert body["action"] is None

    event, actions, override, _ = state(event_id)
    assert event.review_state == "resolved"
    assert not actions
    assert override.outcome == "keep"


def test_hide_creates_action_and_a_confirmed_signature(client, tenant, login):
    event_id = review_event(client, tenant)
    token = login(tenant.moderator.email)

    response = feedback(client, token, event_id, "hide", human_spam=True)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["action"]["type"] == "hide"
    assert body["action"]["status"] == "pending"
    assert body["override"] == {"outcome": "hide", "label": "spam"}

    event, actions, override, signature = state(event_id)
    assert event.review_state == "resolved"
    assert len(actions) == 1 and actions[0].type == "hide"
    assert override.outcome == "hide" and override.label == "spam"
    assert signature is not None and signature.source == "moderator_confirmed"


def test_keep_revokes_a_signature(client, tenant, login):
    event_id = review_event(client, tenant)
    token = login(tenant.moderator.email)
    with SessionLocal() as db:
        event = db.get(Event, event_id)
        db.add(
            SpamSignature(
                tenant_id=event.tenant_id,
                event_id=event.id,
                simhash=1,
                band0=1,
                band1=2,
                band2=3,
                band3=4,
                source="model_hide",
            )
        )
        db.commit()

    assert feedback(client, token, event_id, "keep").status_code == 200

    _, _, _, signature = state(event_id)
    assert signature is not None
    assert signature.revoked_at is not None


def test_restore_hidden_item(client, tenant, login):
    event_id = hidden_event(client, tenant)
    token = login(tenant.moderator.email)
    with SessionLocal() as db:
        event = db.get(Event, event_id)
        event.visibility = "hidden"
        db.commit()

    response = feedback(client, token, event_id, "restore")

    assert response.status_code == 200, response.text
    assert response.json()["action"]["type"] == "restore"
    event, actions, override, _ = state(event_id)
    assert event.review_state == "resolved"
    assert override.outcome == "keep"
    assert any(action.type == "restore" for action in actions)


def test_confirm_hidden_item_promotes_the_signature(client, tenant, login):
    event_id = hidden_event(client, tenant, "h2")
    token = login(tenant.moderator.email)
    with SessionLocal() as db:
        event = db.get(Event, event_id)
        event.visibility = "hidden"
        db.commit()

    response = feedback(client, token, event_id, "confirm", human_spam=True)

    assert response.status_code == 200, response.text
    assert response.json()["action"] is None
    _, _, override, signature = state(event_id)
    assert override.outcome == "hide"
    assert signature is not None and signature.source == "moderator_confirmed"


def test_invalid_transitions_return_409(client, tenant, login):
    hidden_id = hidden_event(client, tenant)
    review_id = review_event(client, tenant, "r9")
    token = login(tenant.owner.email)

    assert feedback(client, token, review_id, "restore").status_code == 409
    assert feedback(client, token, review_id, "confirm").status_code == 409
    assert feedback(client, token, hidden_id, "keep").status_code == 409
    assert feedback(client, token, hidden_id, "hide").status_code == 409

    with SessionLocal() as db:
        actions = db.scalars(select(Action).where(Action.event_id == review_id)).all()
        assert not actions


def test_queue_tabs_and_bulk_action(client, tenant, login):
    review_id = review_event(client, tenant, "q1")
    hidden_event(client, tenant, "q2")
    token = login(tenant.moderator.email)

    review_tab = client.get("/v1/queue?tab=review", headers=bearer(token))
    assert review_tab.status_code == 200
    assert [item["id"] for item in review_tab.json()["items"]] == [review_id]

    bulk = client.post(
        "/v1/queue/bulk",
        headers=bearer(token),
        json={"event_ids": [review_id], "action": "keep"},
    )
    assert bulk.status_code == 200
    assert bulk.json()["results"][0]["ok"] is True

    after = client.get("/v1/queue?tab=review", headers=bearer(token)).json()
    assert after["items"] == []


def test_hidden_tab_lists_pending_before_resolved(client, tenant, login):
    ids = [hidden_event(client, tenant, f"hb{index}") for index in range(3)]
    with SessionLocal() as db:
        for index, event_id in enumerate(ids):
            event = db.get(Event, event_id)
            event.visibility = "hidden"
            if index == 0:
                event.review_state = "resolved"
        db.commit()
    token = login(tenant.moderator.email)

    first = client.get("/v1/queue?tab=hidden&limit=2", headers=bearer(token)).json()
    assert {item["id"] for item in first["items"]} == set(ids[1:])
    assert first["next_cursor"]

    second = client.get(
        f"/v1/queue?tab=hidden&limit=2&cursor={first['next_cursor']}", headers=bearer(token)
    ).json()
    assert [item["id"] for item in second["items"]] == [ids[0]]


def test_events_list_filters_and_cursor(client, tenant, login):
    ingest(client, tenant, "Hang ok", "l1")
    ingest(client, tenant, "Hang ok lan hai", "l2")
    token = login(tenant.owner.email)

    first = client.get("/v1/events?limit=1", headers=bearer(token))
    assert first.status_code == 200
    body = first.json()
    assert len(body["items"]) == 1
    assert body["next_cursor"]

    second = client.get(f"/v1/events?limit=1&cursor={body['next_cursor']}", headers=bearer(token))
    assert second.json()["items"][0]["id"] != body["items"][0]["id"]

    search = client.get("/v1/events?q=lan%20hai", headers=bearer(token))
    assert [item["external_id"] for item in search.json()["items"]] == ["l2"]
