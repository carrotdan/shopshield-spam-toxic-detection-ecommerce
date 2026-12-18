from sqlalchemy import func, select

from app.db.models import Event
from app.db.session import SessionLocal
from tests.conftest import bearer


def event_payload(external_id: str = "rev_1", **overrides) -> dict:
    payload = {
        "external_id": external_id,
        "product": {"id": "22", "name": "Case A"},
        "author": {"display_name": "Lan", "id": "u_77"},
        "rating": 1,
        "text": "Giao nhanh, gọi 0901234567 để đặt thêm",
        "created_at": "2026-01-02T03:04:05Z",
    }
    payload.update(overrides)
    return payload


def event_count() -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Event))


def test_ingest_stores_queued_event(client, tenant):
    response = client.post("/v1/events", headers=bearer(tenant.api_key), json=event_payload())

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"

    with SessionLocal() as db:
        event = db.get(Event, body["event_id"])
        assert event is not None
        assert event.status == "queued"
        assert event.tenant_id == tenant.tenant_id
        assert event.channel_id == tenant.channel.id
        assert event.author_display == "Lan"
        assert event.author_key is not None and event.author_key != "u_77"
        assert event.text_hash is not None


def test_ingest_is_idempotent_on_external_id(client, tenant):
    first = client.post("/v1/events", headers=bearer(tenant.api_key), json=event_payload("rev_9"))
    second = client.post("/v1/events", headers=bearer(tenant.api_key), json=event_payload("rev_9"))

    assert first.status_code == 202
    assert second.status_code == 200
    assert first.json()["event_id"] == second.json()["event_id"]
    assert event_count() == 1


def test_revoked_api_key_is_rejected(client, tenant, login):
    token = login(tenant.owner.email)
    created = client.post("/v1/api-keys", headers=bearer(token), json={"name": "second"})
    assert created.status_code == 201
    full_key = created.json()["api_key"]
    key_id = created.json()["id"]

    assert (
        client.post("/v1/events", headers=bearer(full_key), json=event_payload()).status_code == 202
    )

    revoked = client.delete(f"/v1/api-keys/{key_id}", headers=bearer(token))
    assert revoked.status_code == 204

    response = client.post("/v1/events", headers=bearer(full_key), json=event_payload("rev_2"))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert event_count() == 1


def test_api_key_cannot_ingest_into_another_tenants_channel(client, tenant, other_tenant):
    payload = event_payload(channel=str(other_tenant.channel.id))

    response = client.post("/v1/events", headers=bearer(tenant.api_key), json=payload)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert event_count() == 0


def test_validation_and_auth_errors_use_the_envelope(client, tenant):
    missing_field = client.post(
        "/v1/events",
        headers=bearer(tenant.api_key),
        json={"external_id": "", "text": "x"},
    )
    assert missing_field.status_code == 422
    error = missing_field.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"]["errors"]

    no_auth = client.post("/v1/events", json=event_payload())
    assert no_auth.status_code == 401
    assert no_auth.json()["error"]["code"] == "unauthorized"

    bad_key = client.post("/v1/events", headers=bearer("ssk_deadbeef_nope"), json=event_payload())
    assert bad_key.status_code == 401
    assert bad_key.json()["error"]["code"] == "unauthorized"


def test_batch_ingest_returns_per_item_results(client, tenant):
    body = {"events": [event_payload("b1"), event_payload("b2"), event_payload("b1")]}

    response = client.post("/v1/events/batch", headers=bearer(tenant.api_key), json=body)

    assert response.status_code == 202
    results = response.json()["results"]
    assert [item["created"] for item in results] == [True, True, False]
    assert results[0]["event_id"] == results[2]["event_id"]
    assert event_count() == 2
