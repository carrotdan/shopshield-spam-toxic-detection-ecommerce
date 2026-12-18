"""Channel endpoints: encrypted config, secrets never returned, SSRF guard."""

import httpx
import respx

from app.config import settings
from tests.conftest import bearer

BASE = "http://store.test"
WOO_CONFIG = {"base_url": BASE, "consumer_key": "ck_abc", "consumer_secret": "cs_secret"}


def test_create_channel_keeps_secrets_out_of_responses(client, tenant, login):
    token = login(tenant.owner.email)

    created = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={"type": "woocommerce", "name": "shop", "config": WOO_CONFIG},
    )

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["has_secret"] is True
    assert body["type"] == "woocommerce"
    assert body["poll_cursor"]["after"]
    assert "config" not in body
    assert "cs_secret" not in created.text

    listed = client.get("/v1/channels", headers=bearer(token)).json()["items"]
    assert body["id"] in {item["id"] for item in listed}
    assert "cs_secret" not in str(listed)


def test_update_channel_merges_config_and_can_pause(client, tenant, login):
    token = login(tenant.owner.email)
    created = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={"type": "woocommerce", "name": "shop", "config": WOO_CONFIG},
    ).json()

    updated = client.put(
        f"/v1/channels/{created['id']}",
        headers=bearer(token),
        json={"status": "paused", "config": {"base_url": "http://store2.test"}},
    )

    assert updated.status_code == 200
    assert updated.json()["status"] == "paused"
    assert updated.json()["has_secret"] is True


def test_test_connection_uses_the_stored_config(client, tenant, login):
    token = login(tenant.owner.email)
    created = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={"type": "woocommerce", "name": "shop", "config": WOO_CONFIG},
    ).json()

    with respx.mock(assert_all_called=True) as mock:
        mock.get(url__startswith=f"{BASE}/wp-json/wc/v3/products/reviews").mock(
            return_value=httpx.Response(200, json=[])
        )
        result = client.post(f"/v1/channels/{created['id']}/test", headers=bearer(token))

    assert result.status_code == 200
    assert result.json() == {"ok": True, "detail": "ok"}


def test_ssrf_guard_rejects_private_hosts_when_disabled(client, tenant, login, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_URLS", False)
    token = login(tenant.owner.email)

    response = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={
            "type": "woocommerce",
            "name": "local",
            "config": {
                "base_url": "http://localhost:8080",
                "consumer_key": "ck_a",
                "consumer_secret": "cs_b",
            },
        },
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"


def test_simulator_channel_needs_no_config_and_has_no_actions(client, tenant, login):
    token = login(tenant.owner.email)

    created = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={"type": "simulator", "name": "sim", "config": {}},
    )

    assert created.status_code == 201, created.text
    result = client.post(f"/v1/channels/{created.json()['id']}/test", headers=bearer(token))
    assert result.status_code == 200
    assert result.json()["ok"] is True


def test_moderator_cannot_create_channels(client, tenant, login):
    token = login(tenant.moderator.email)

    response = client.post(
        "/v1/channels",
        headers=bearer(token),
        json={"type": "woocommerce", "name": "shop", "config": WOO_CONFIG},
    )

    assert response.status_code == 403
