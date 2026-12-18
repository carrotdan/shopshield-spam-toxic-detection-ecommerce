"""Stats endpoints must agree with the decisions they summarise."""

from sqlalchemy import func, select

from app.db.models import Decision
from app.db.session import SessionLocal
from app.ml.backend import Scores
from app.ml.dummy_backend import DummyBackend, FixedScoresBackend
from app.moderation.normalize import normalize
from app.moderation.pipeline import process_batch
from tests.conftest import bearer
from tests.test_queue import ingest

TOXIC = "Do ngu that, khong bao gio mua lai"


def test_overview_and_layers_match_the_decisions(client, tenant, login):
    ingest(client, tenant, "Hang ok, giao nhanh", "s1")
    ingest(client, tenant, "Goi 0901234567 de dat hang", "s2")
    ingest(client, tenant, TOXIC, "s3")
    process_batch(
        SessionLocal,
        FixedScoresBackend(
            {
                normalize("Hang ok, giao nhanh").model_text: Scores(0.05, 0.05),
                normalize("Goi 0901234567 de dat hang").model_text: Scores(0.05, 0.9),
                normalize(TOXIC).model_text: Scores(0.7, 0.05),
            }
        ),
        "test-worker",
        32,
    )
    token = login(tenant.owner.email)

    overview = client.get("/v1/stats/overview?days=7", headers=bearer(token)).json()
    layers = client.get("/v1/stats/layers?days=7", headers=bearer(token)).json()

    with SessionLocal() as db:
        total = db.scalar(
            select(func.count()).select_from(Decision).where(Decision.tenant_id == tenant.tenant_id)
        )
        hidden = db.scalar(
            select(func.count())
            .select_from(Decision)
            .where(Decision.tenant_id == tenant.tenant_id, Decision.decision == "HIDE")
        )

    assert overview["items"] == total == 3
    assert overview["auto_hidden"] == hidden == 1
    assert overview["needs_review"] == 1
    assert overview["approved"] == 1
    assert overview["median_latency_ms"] is not None
    assert sum(row["count"] for row in overview["per_day"]) == 3
    assert overview["top_reasons"]
    assert 0.0 <= overview["share_before_model"] <= 1.0

    assert layers["items"] == 3
    assert sum(row["count"] for row in layers["rows"]) == 3
    assert layers["share_before_model"] == overview["share_before_model"]


def test_stats_are_tenant_scoped(client, tenant, other_tenant, login):
    ingest(client, tenant, "Hang ok", "t1")
    ingest(client, other_tenant, "Hang ok", "t2")
    process_batch(SessionLocal, DummyBackend(), "test-worker", 32)

    mine = client.get("/v1/stats/overview", headers=bearer(login(tenant.owner.email))).json()
    theirs = client.get(
        "/v1/stats/overview", headers=bearer(login(other_tenant.owner.email))
    ).json()

    assert mine["items"] == 1
    assert theirs["items"] == 1
