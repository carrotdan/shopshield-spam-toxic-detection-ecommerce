from tests.conftest import bearer

POLICY = {
    "mode": "active",
    "toxic": {"review": 0.55, "hide": 0.90},
    "spam": {"review": 0.50, "hide": 0.85},
}


def test_moderator_cannot_put_policy(client, tenant, login):
    token = login(tenant.moderator.email)

    response = client.put("/v1/policy", headers=bearer(token), json=POLICY)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_owner_can_read_and_put_policy(client, tenant, login):
    token = login(tenant.owner.email)

    before = client.get("/v1/policy", headers=bearer(token))
    assert before.status_code == 200
    assert before.json()["policy_version"] == 1

    put = client.put("/v1/policy", headers=bearer(token), json=POLICY)
    assert put.status_code == 200
    body = put.json()
    assert body["policy_version"] == 2
    assert body["policy"]["mode"] == "active"
    assert body["policy"]["spam"] == {"review": 0.50, "hide": 0.85}
    assert body["policy"]["burst"]["max_per_window"] == 3
    assert body["policy"]["version"] == 2

    moderator_token = login(tenant.moderator.email)
    read = client.get("/v1/policy", headers=bearer(moderator_token))
    assert read.status_code == 200
    assert read.json()["policy_version"] == 2


def test_moderator_cannot_manage_users_and_keys(client, tenant, login):
    token = login(tenant.moderator.email)

    users = client.get("/v1/users", headers=bearer(token))
    keys = client.post("/v1/api-keys", headers=bearer(token), json={"name": "nope"})

    assert users.status_code == 403
    assert keys.status_code == 403


def test_admin_creates_tenant_with_owner(client, admin, login):
    admin_token = login(*admin)

    response = client.post(
        "/v1/tenants",
        headers=bearer(admin_token),
        json={
            "name": "Second Shop",
            "slug": "second-shop",
            "owner_email": "boss@second.test",
            "owner_password": "owner-password-123",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["slug"] == "second-shop"

    owner_token = login("boss@second.test", "owner-password-123")
    me = client.get("/v1/auth/me", headers=bearer(owner_token))
    assert me.json()["tenant_id"] == body["id"]
    assert me.json()["role"] == "owner"

    duplicate = client.post(
        "/v1/tenants",
        headers=bearer(admin_token),
        json={
            "name": "Second Shop again",
            "slug": "second-shop",
            "owner_email": "other@second.test",
            "owner_password": "owner-password-123",
        },
    )
    assert duplicate.status_code == 409
