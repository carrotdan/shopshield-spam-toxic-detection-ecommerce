"""L1.5 near-duplicate memory: SimHash maths, band lookup and live pipeline effects."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.models import Event, SpamSignature
from app.db.session import SessionLocal
from app.ml.backend import Scores
from app.ml.dummy_backend import FixedScoresBackend
from app.moderation.dedup import (
    bands_for_norm_key,
    find_near_dup,
    hamming,
    simhash_64,
    simhash_bands,
)
from app.moderation.normalize import build_views, norm_key
from app.moderation.pipeline import process_batch
from tests.conftest import bearer

SPAM = "Mua ngay gia cuc re, goi 0901234567 de dat hang nhanh nhe moi nguoi oi"
# Light variants: changed phone digits and extra punctuation must stay close.
VARIANT_DIGITS = "Mua ngay gia cuc re, goi 0901765432 de dat hang nhanh nhe moi nguoi oi"
VARIANT_PUNCT = "Mua ngay gia cuc re, goi 0901234567 de dat hang nhanh nhe moi nguoi oi!!!"
UNRELATED = "Giao hang hoi cham nhung chat lieu tot va dong goi can than, minh se mua lai"

LONG_SPAM = SPAM


def keys(text: str) -> str:
    return norm_key(build_views(text).norm_text)


def test_light_variants_stay_within_three_bits():
    base = simhash_64(keys(SPAM))
    assert hamming(base, simhash_64(keys(VARIANT_DIGITS))) <= 3
    assert hamming(base, simhash_64(keys(VARIANT_PUNCT))) <= 3


def test_unrelated_text_is_far_away():
    assert hamming(simhash_64(keys(SPAM)), simhash_64(keys(UNRELATED))) > 3


def test_short_text_gets_no_bands():
    assert simhash_bands("Hang ok") is None
    assert bands_for_norm_key("ngan qua") is None


def test_band_lookup_finds_the_neighbour(client, tenant):
    bands = simhash_bands(SPAM)
    assert bands is not None
    with SessionLocal() as db:
        event = _seed_event(tenant, db)
        db.add(
            SpamSignature(
                tenant_id=tenant.tenant_id,
                event_id=event.id,
                simhash=bands["simhash"],
                band0=bands["band0"],
                band1=bands["band1"],
                band2=bands["band2"],
                band3=bands["band3"],
                source="moderator_confirmed",
            )
        )
        db.commit()

        variant = simhash_bands(VARIANT_DIGITS)
        match = find_near_dup(db, tenant.tenant_id, variant)
        assert match is not None
        signature, distance = match
        assert signature.source == "moderator_confirmed"
        assert distance <= 3

        assert find_near_dup(db, tenant.tenant_id, simhash_bands(UNRELATED)) is None


def test_revoked_or_stale_signature_is_ignored(client, tenant):
    bands = simhash_bands(SPAM)
    with SessionLocal() as db:
        event = _seed_event(tenant, db)
        signature = SpamSignature(
            tenant_id=tenant.tenant_id,
            event_id=event.id,
            simhash=bands["simhash"],
            band0=bands["band0"],
            band1=bands["band1"],
            band2=bands["band2"],
            band3=bands["band3"],
            source="model_hide",
            revoked_at=datetime.now(UTC),
        )
        db.add(signature)
        db.commit()
        assert find_near_dup(db, tenant.tenant_id, simhash_bands(SPAM)) is None

        signature.revoked_at = None
        signature.created_at = datetime.now(UTC) - timedelta(days=31)
        db.commit()
        assert find_near_dup(db, tenant.tenant_id, simhash_bands(SPAM)) is None


def _seed_event(tenant, db):
    event = Event(
        tenant_id=tenant.tenant_id,
        channel_id=tenant.channel.id,
        external_id="seed",
        product_external_id="1",
        text="seed text",
        text_hash="0",
        norm_hash="0",
        received_at=datetime.now(UTC),
    )
    db.add(event)
    db.commit()
    return event


def _ingest_and_run(client, tenant, text: str, external_id: str, spam: float):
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
    event_id = response.json()["event_id"]
    backend = FixedScoresBackend({build_views(text).model_text: Scores(0.05, spam)})
    process_batch(SessionLocal, backend, "test-worker", 16)
    return event_id, backend


def test_auto_hide_writes_a_signature(client, tenant):
    event_id, _ = _ingest_and_run(client, tenant, SPAM, "nd1", 0.99)

    with SessionLocal() as db:
        signature = db.scalar(select(SpamSignature).where(SpamSignature.event_id == event_id))
        assert signature is not None
        assert signature.source == "model_hide"
        assert signature.revoked_at is None


def test_review_does_not_write_a_signature(client, tenant):
    event_id, _ = _ingest_and_run(client, tenant, SPAM, "nd2", 0.70)

    with SessionLocal() as db:
        assert db.scalar(select(SpamSignature).where(SpamSignature.event_id == event_id)) is None


def test_confirmed_neighbour_hides_a_weak_copy(client, tenant):
    source_id, _ = _ingest_and_run(client, tenant, SPAM, "nd3", 0.99)
    with SessionLocal() as db:
        signature = db.scalar(select(SpamSignature).where(SpamSignature.event_id == source_id))
        signature.source = "moderator_confirmed"
        db.commit()

    copy_id, _ = _ingest_and_run(client, tenant, VARIANT_DIGITS, "nd4", 0.05)

    with SessionLocal() as db:
        from app.db.models import Decision

        decision = db.scalar(
            select(Decision)
            .where(Decision.event_id == copy_id)
            .order_by(Decision.created_at.desc())
        )
        assert decision.decision == "HIDE"
        codes = [reason["code"] for reason in decision.reasons]
        assert "near_dup" in codes
        near = next(reason for reason in decision.reasons if reason["code"] == "near_dup")
        assert near["meta"]["neighbor_source"] == "moderator_confirmed"


def test_keep_revoked_signature_is_not_reused(client, tenant, login):
    source_id, _ = _ingest_and_run(client, tenant, SPAM, "nd5", 0.99)
    token = login(tenant.owner.email)
    with SessionLocal() as db:
        event = db.get(Event, source_id)
        event.visibility = "hidden"
        db.commit()
    assert (
        client.post(
            f"/v1/events/{source_id}/feedback",
            headers=bearer(token),
            json={"action": "restore"},
        ).status_code
        == 200
    )

    copy_id, _ = _ingest_and_run(client, tenant, VARIANT_PUNCT, "nd6", 0.05)

    with SessionLocal() as db:
        from app.db.models import Decision

        decision = db.scalar(
            select(Decision)
            .where(Decision.event_id == copy_id)
            .order_by(Decision.created_at.desc())
        )
        assert decision.decision == "APPROVE"
