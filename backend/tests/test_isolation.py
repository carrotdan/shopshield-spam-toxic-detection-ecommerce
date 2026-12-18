from tests.conftest import bearer
from tests.test_events import event_payload


def ingest(client, fixture, external_id: str) -> str:
    response = client.post(
        "/v1/events", headers=bearer(fixture.api_key), json=event_payload(external_id)
    )
    assert response.status_code == 202, response.text
    return response.json()["event_id"]


def test_tenant_cannot_read_another_tenants_event(client, tenant, other_tenant, login):
    own_id = ingest(client, tenant, "own_1")
    foreign_id = ingest(client, other_tenant, "foreign_1")

    token = login(tenant.owner.email)
    own = client.get(f"/v1/events/{own_id}", headers=bearer(token))
    assert own.status_code == 200
    assert own.json()["id"] == own_id

    foreign = client.get(f"/v1/events/{foreign_id}", headers=bearer(token))
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "not_found"


def test_moderator_cannot_read_another_tenants_event(client, tenant, other_tenant, login):
    foreign_id = ingest(client, other_tenant, "foreign_2")

    token = login(tenant.moderator.email)
    response = client.get(f"/v1/events/{foreign_id}", headers=bearer(token))

    assert response.status_code == 404
