"""Policy impact preview (docs/05 `POST /v1/policy/simulate`)."""

from tests.conftest import bearer
from tests.test_queue import hidden_event, review_event


def simulate(client, token: str, policy: dict) -> dict:
    response = client.post("/v1/policy/simulate", headers=bearer(token), json={"policy": policy})
    assert response.status_code == 200, response.text
    return response.json()


def test_simulate_reproduces_stored_decisions_with_the_stored_policy(client, tenant, login):
    review_event(client, tenant, "s1")
    hidden_event(client, tenant, "s2")
    token = login(tenant.owner.email)
    policy = client.get("/v1/policy", headers=bearer(token)).json()["policy"]

    body = simulate(client, token, policy)

    assert body["changed"] == 0
    assert body["flips"] == {}
    assert body["counts"] == {"APPROVE": 0, "REVIEW": 1, "HIDE": 1}
    assert body["items"] == 2


def test_simulate_reports_flips_for_a_stricter_policy(client, tenant, login):
    review_event(client, tenant, "s3")
    token = login(tenant.owner.email)
    policy = client.get("/v1/policy", headers=bearer(token)).json()["policy"]
    stricter = {**policy, "toxic": {"review": 0.85, "hide": 0.9}}

    body = simulate(client, token, stricter)

    assert body["flips"] == {"REVIEW->APPROVE": 1}
    assert body["changed"] == 1
    assert body["counts"]["APPROVE"] == 1


def test_policy_update_stores_low_rating_guard_parameters(client, tenant, login):
    token = login(tenant.owner.email)
    policy = client.get("/v1/policy", headers=bearer(token)).json()["policy"]
    policy["protect_low_rating"] = {"enabled": True, "max_rating": 3, "toxic_hide_min": 0.97}

    response = client.put("/v1/policy", headers=bearer(token), json=policy)
    assert response.status_code == 200, response.text

    stored = client.get("/v1/policy", headers=bearer(token)).json()["policy"]
    assert stored["protect_low_rating"] == {
        "enabled": True,
        "max_rating": 3,
        "toxic_hide_min": 0.97,
    }

    policy["protect_low_rating"]["toxic_hide_min"] = 1.5
    bad = client.put("/v1/policy", headers=bearer(token), json=policy)
    assert bad.status_code == 400
