"""End-to-end: ingest -> process_batch (Dummy backend) -> decision + action rows."""

from sqlalchemy import select

from app.db.models import Action, Channel, Decision, Event, Override
from app.db.session import SessionLocal
from app.ml.dummy_backend import DummyBackend
from app.moderation.pipeline import process_batch
from tests.conftest import bearer
from tests.test_events import event_payload


def ingest(client, tenant, text: str, external_id: str = "p1", **extra) -> str:
    payload = event_payload(external_id, text=text, **extra)
    response = client.post("/v1/events", headers=bearer(tenant.api_key), json=payload)
    assert response.status_code == 202, response.text
    return response.json()["event_id"]


def run_worker(limit: int = 32) -> int:
    return process_batch(SessionLocal, DummyBackend(), "test-worker", limit)


def current_rows():
    with SessionLocal() as db:
        decisions = db.scalars(select(Decision).order_by(Decision.created_at)).all()
        actions = db.scalars(select(Action)).all()
        events = {str(event.id): event for event in db.scalars(select(Event)).all()}
        return decisions, actions, events


def test_spam_with_phone_is_hidden_with_a_pending_action(client, tenant):
    event_id = ingest(client, tenant, "Giao hang nhanh, goi 0901234567 de dat them")

    assert run_worker() == 1

    decisions, actions, events = current_rows()
    assert len(decisions) == 1
    decision = decisions[0]
    assert decision.decision == "HIDE"
    assert decision.labels == ["spam"]
    assert decision.layer == "l2_model"
    assert decision.p_spam == 0.9
    assert decision.policy_version == tenant.tenant.policy_version
    assert decision.shadow is False
    codes = {reason["code"] for reason in decision.reasons}
    assert {"contact_phone", "model_spam"} <= codes
    assert decision.evidence["phone"] is True

    assert len(actions) == 1
    assert actions[0].type == "hide"
    assert actions[0].status == "pending"

    event = events[event_id]
    assert event.status == "done"
    assert event.review_state == "pending"
    # Visibility changes only when the hide action succeeds (docs/05).
    assert event.visibility == "visible"
    assert event.norm_hash is not None


def test_harmless_text_is_approved(client, tenant):
    ingest(client, tenant, "Hang ok, giao nhanh", "p2")

    run_worker()

    decisions, actions, events = current_rows()
    assert decisions[0].decision == "APPROVE"
    assert decisions[0].layer == "l2_model"
    assert not actions
    assert events[str(decisions[0].event_id)].review_state == "none"


def test_emoji_only_text_skips_the_model(client, tenant):
    ingest(client, tenant, "😀😀", "p3")

    run_worker()

    decisions, _, _ = current_rows()
    assert decisions[0].decision == "APPROVE"
    assert decisions[0].layer == "l0_empty"


def test_shadow_mode_stores_the_decision_without_actions(client, tenant, login):
    token = login(tenant.owner.email)
    policy = {
        "mode": "shadow",
        "toxic": {"review": 0.6, "hide": 0.95},
        "spam": {"review": 0.6, "hide": 0.95},
    }
    assert client.put("/v1/policy", headers=bearer(token), json=policy).status_code == 200
    ingest(client, tenant, "Giao hang nhanh, goi 0901234567", "p4")

    run_worker()

    decisions, actions, events = current_rows()
    assert decisions[0].decision == "HIDE"
    assert decisions[0].shadow is True
    assert not actions
    assert events[str(decisions[0].event_id)].review_state == "pending"


def test_policy_review_only_downgrades_hide(client, tenant, login):
    token = login(tenant.owner.email)
    policy = {
        "mode": "review_only",
        "toxic": {"review": 0.6, "hide": 0.95},
        "spam": {"review": 0.6, "hide": 0.95},
    }
    assert client.put("/v1/policy", headers=bearer(token), json=policy).status_code == 200
    ingest(client, tenant, "Giao hang nhanh, goi 0901234567", "p5")

    run_worker()

    decisions, actions, _ = current_rows()
    assert decisions[0].decision == "REVIEW"
    assert any(reason["code"] == "mode_review_only" for reason in decisions[0].reasons)
    assert not actions


def test_blacklist_hide_short_circuits_the_model(client, tenant, login):
    token = login(tenant.owner.email)
    rule = {"kind": "blacklist", "pattern": "mua ban tai day", "action": "hide", "label": "spam"}
    assert client.post("/v1/rules", headers=bearer(token), json=rule).status_code == 201
    ingest(client, tenant, "Mua ban tai day, gia re", "p6")

    run_worker()

    decisions, actions, _ = current_rows()
    decision = decisions[0]
    assert decision.decision == "HIDE"
    assert decision.layer == "l1_rules"
    assert decision.p_spam is None
    assert len(actions) == 1


def test_simulator_channel_hides_without_an_action(client, tenant):
    with SessionLocal() as db:
        channel = Channel(tenant_id=tenant.tenant_id, type="simulator", name="sim")
        db.add(channel)
        db.commit()
        channel_id = str(channel.id)

    ingest(
        client,
        tenant,
        "Giao hang nhanh, goi 0901234567 de dat them",
        "p10",
        channel=channel_id,
    )

    assert run_worker() == 1

    decisions, actions, _ = current_rows()
    assert decisions[0].decision == "HIDE"
    assert not actions


def test_moderator_override_keep_wins_over_the_model(client, tenant, login):
    event_id = ingest(client, tenant, "Giao hang nhanh, goi 0901234567", "p7")
    with SessionLocal() as db:
        event = db.get(Event, event_id)
        db.add(Override(tenant_id=tenant.tenant_id, norm_hash=event.norm_hash, outcome="keep"))
        db.commit()

    run_worker()

    decisions, actions, events = current_rows()
    assert decisions[0].decision == "APPROVE"
    assert decisions[0].layer == "l1_memory"
    assert not actions
    assert events[event_id].review_state == "none"


def test_identical_text_reuses_the_cached_decision(client, tenant):
    ingest(client, tenant, "Giao hang nhanh, goi 0901234567", "p8")
    run_worker()
    ingest(client, tenant, "Giao hang nhanh, goi 0901234567", "p9")
    run_worker()

    decisions, _, _ = current_rows()
    assert len(decisions) == 2
    assert decisions[1].layer == "l1_memory"
    assert any(reason["code"] == "exact_dup_cache" for reason in decisions[1].reasons)
    assert decisions[1].decision == decisions[0].decision


def test_malformed_ipv6_url_does_not_crash_contact_evidence():
    from app.moderation.normalize import normalize
    from app.moderation.rules import contact_evidence

    evidence, _ = contact_evidence(normalize("see http://[::1:broken/path"), [])
    assert evidence.url is True


def test_blacklist_evaluates_all_matching_rules():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, blacklist_signals

    rules = [
        RuleSpec(kind="blacklist", pattern="spam_word", action="review", label="toxic"),
        RuleSpec(kind="blacklist", pattern="spam_word", action="hide", label="spam"),
    ]
    signals = blacklist_signals(normalize("co spam_word trong nay"), rules)
    assert len(signals) == 2
    assert {s.severity for s in signals} == {"REVIEW", "HIDE"}
    assert {s.label for s in signals} == {"toxic", "spam"}


def test_blacklist_accented_rule_hides_from_api_to_worker(client, tenant, login):
    token = login(tenant.owner.email)
    rule = {"kind": "blacklist", "pattern": "cặc", "action": "hide", "label": "toxic"}
    assert client.post("/v1/rules", headers=bearer(token), json=rule).status_code == 201
    ingest(client, tenant, "Hàng này là cặc, đừng mua", "p6b")
    ingest(client, tenant, "Các bạn ơi, giao hàng nhanh", "p6c")

    run_worker()

    decisions, actions, _ = current_rows()
    hidden = next(d for d in decisions if d.decision == "HIDE")
    assert hidden.layer == "l1_rules"
    assert hidden.labels == ["toxic"]
    assert hidden.p_toxic is None
    assert len(actions) == 1
    approved = next(d for d in decisions if d.decision != "HIDE")
    assert "blacklist_hit" not in {reason["code"] for reason in approved.reasons}


def test_blacklist_accented_pattern_matches_accented_text_only():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, blacklist_signals

    rules = [
        RuleSpec(kind="blacklist", pattern="cặc", action="hide", label="toxic"),
        RuleSpec(kind="blacklist", pattern="lồn", action="hide", label="toxic"),
        RuleSpec(kind="blacklist", pattern="địt mẹ mày", action="hide", label="toxic"),
    ]
    hits = blacklist_signals(normalize("Hàng này là cặc, lồn thật"), rules)
    assert len(hits) == 2
    assert {s.severity for s in hits} == {"HIDE"}
    # Uppercase, NFC/NFD variants and letter padding still match.
    assert blacklist_signals(normalize("ĐỊT MẸ MÀY"), rules)
    assert blacklist_signals(normalize("c.ặ.c"), rules)
    # Accent-folded collisions (các, lớn) must not match an accented pattern.
    assert not blacklist_signals(normalize("Các bạn ơi, hàng lớn thật"), rules)


def test_blacklist_unaccented_pattern_matches_accented_and_unaccented_text():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, blacklist_signals

    rules = [RuleSpec(kind="blacklist", pattern="cac", action="hide", label="toxic")]
    assert blacklist_signals(normalize("Hàng này là cặc"), rules)
    assert blacklist_signals(normalize("hang nay la c4c"), rules)
    assert not blacklist_signals(normalize("hang nay la cacao"), rules)


def test_blacklist_plain_pattern_requires_whole_tokens():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, blacklist_signals

    rules = [
        RuleSpec(kind="blacklist", pattern="cặc", action="hide", label="toxic"),
        RuleSpec(kind="blacklist", pattern="lon", action="hide", label="toxic"),
    ]
    assert not blacklist_signals(normalize("mua balon ve cho con"), rules)
    assert not blacklist_signals(normalize("cặcbiệt"), rules)
    assert blacklist_signals(normalize("mua balon, lon that"), rules)


def test_blacklist_regex_matches_accented_text():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, blacklist_signals

    rules = [
        RuleSpec(
            kind="blacklist",
            pattern=r"cặc|(?<!\w)lồn(?!\w)",
            is_regex=True,
            action="review",
            label="toxic",
        )
    ]
    assert blacklist_signals(normalize("Hàng này là cặc"), rules)
    assert blacklist_signals(normalize("Hàng này là lồn"), rules)
    assert not blacklist_signals(normalize("Các bạn ơi"), rules)


def test_whitelist_phrase_requires_whole_phrase():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, contact_evidence

    full = [RuleSpec(kind="whitelist_phrase", pattern="liên hệ")]
    partial = [RuleSpec(kind="whitelist_phrase", pattern="lien")]
    ev_full, _ = contact_evidence(normalize("liên hệ shop để đặt hàng"), full)
    assert ev_full.keyword is False
    assert ev_full.whitelisted_contact is True
    ev_partial, _ = contact_evidence(normalize("liên hệ shop để đặt hàng"), partial)
    assert ev_partial.keyword is True
    assert ev_partial.whitelisted_contact is False


def test_whitelist_phone_requires_exact_match_not_substring():
    from app.moderation.normalize import normalize
    from app.moderation.rules import RuleSpec, contact_evidence

    rules = [RuleSpec(kind="whitelist_phone", pattern="0901234567", action="review")]

    # Prefix/partial should not match a longer number; +84 form of the same number should match.
    partial_rules = [RuleSpec(kind="whitelist_phone", pattern="090123456", action="review")]
    ev_no_sub, _ = contact_evidence(normalize("goi 0901234567"), partial_rules)
    assert ev_no_sub.phone is True
    assert ev_no_sub.whitelisted_contact is False

    ev_plus84, _ = contact_evidence(normalize("goi +84 901 234 567"), rules)
    assert ev_plus84.phone is False
    assert ev_plus84.whitelisted_contact is True
