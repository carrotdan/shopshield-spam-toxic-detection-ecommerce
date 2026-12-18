"""Pipeline orchestration: L0 -> memory/cache -> rules -> model batch -> decide -> persist.

`decide()` stays pure; this module builds its inputs from the database and persists the result
in one transaction per event (docs/02 §Queue mechanics).
"""

import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.models import Action, Channel, Decision, Event, Rule, SpamSignature, Tenant
from app.ml.backend import ModelBackend
from app.ml.explain import explain_batch, should_explain
from app.moderation.constants import LAYER_MEMORY, LAYER_RULES
from app.moderation.decide import decide
from app.moderation.dedup import (
    bands_for_norm_key,
    count_author_events,
    find_exact_cache,
    find_near_dup,
    find_override,
)
from app.moderation.normalize import build_views, norm_key
from app.moderation.policy import merge_policy
from app.moderation.rules import RuleSpec, blacklist_signals, contact_evidence
from app.moderation.types import Evidence, Result, Signal, Views
from app.worker.claim import claim_batch

logger = logging.getLogger("shopshield.pipeline")

MAX_ATTEMPTS = 3


@dataclass
class Plan:
    event_id: UUID
    tenant_id: UUID
    channel_id: UUID
    channel_type: str | None
    rating: int | None
    views: Views
    evidence: Evidence
    signals_pre: list[Signal]
    policy: dict
    policy_version: int
    short_circuit: Result | None = None
    started: float = field(default_factory=time.monotonic)


def _rule_specs(db: Session, tenant_id: UUID) -> list[RuleSpec]:
    rows = db.scalars(select(Rule).where(Rule.tenant_id == tenant_id, Rule.enabled.is_(True))).all()
    return [
        RuleSpec(
            kind=row.kind,
            pattern=row.pattern,
            is_regex=row.is_regex,
            action=row.action,
            label=row.label,
        )
        for row in rows
    ]


def _memory_result(override) -> Result:
    if override.outcome == "keep":
        return Result(
            decision="APPROVE",
            labels=[],
            layer=LAYER_MEMORY,
            signals=[Signal(LAYER_MEMORY, "moderator_override", "APPROVE", None, "override keep")],
        )
    label = override.label if override.label in ("toxic", "spam") else None
    return Result(
        decision="HIDE",
        labels=[label] if label else [],
        layer=LAYER_MEMORY,
        signals=[Signal(LAYER_MEMORY, "moderator_override", "HIDE", label, "override hide")],
    )


def build_plan(
    db: Session,
    event: Event,
    backend: ModelBackend | None,
    *,
    rule_specs: list[RuleSpec] | None = None,
) -> Plan:
    tenant = db.get(Tenant, event.tenant_id)
    if tenant is None:
        raise LookupError("tenant missing")
    policy = merge_policy(tenant.policy)
    views = build_views(event.text or "")

    channel = db.get(Channel, event.channel_id)
    plan = Plan(
        event_id=event.id,
        tenant_id=event.tenant_id,
        channel_id=event.channel_id,
        channel_type=channel.type if channel is not None else None,
        rating=event.rating,
        views=views,
        evidence=Evidence(),
        signals_pre=[],
        policy=policy,
        policy_version=tenant.policy_version,
    )

    if views.is_empty:
        plan.short_circuit = Result(
            decision="APPROVE",
            labels=[],
            layer="l0_empty",
            signals=[Signal("l0_empty", "empty_text", "APPROVE", None, "empty text")],
            p_toxic=None,
            p_spam=None,
        )
        return plan

    override = find_override(db, tenant.id, views.norm_hash)
    if override is not None:
        plan.short_circuit = _memory_result(override)
        return plan

    if backend is not None:
        cached = find_exact_cache(
            db,
            tenant_id=tenant.id,
            text_hash=views.text_hash,
            policy_version=tenant.policy_version,
            model_version=backend.version,
            exclude_event_id=event.id,
        )
        if cached is not None:
            plan.short_circuit = Result(
                decision=cached.decision,
                labels=list(cached.labels or []),
                layer=LAYER_MEMORY,
                signals=[
                    Signal(
                        LAYER_MEMORY,
                        "exact_dup_cache",
                        cached.decision,
                        None,
                        "copied from an identical text",
                    )
                ],
                p_toxic=cached.p_toxic,
                p_spam=cached.p_spam,
                thresholds=cached.thresholds or {},
            )
            return plan

    if rule_specs is None:
        rule_specs = _rule_specs(db, tenant.id)
    evidence, contact_signals = contact_evidence(views, rule_specs)
    blacklist = blacklist_signals(views, rule_specs)

    plan.evidence = evidence
    if any(signal.severity == "HIDE" for signal in blacklist):
        hide_signal = next(s for s in blacklist if s.severity == "HIDE")
        plan.short_circuit = Result(
            decision="HIDE",
            labels=[hide_signal.label] if hide_signal.label else [],
            layer=LAYER_RULES,
            signals=blacklist,
        )
        return plan

    signals = contact_signals + blacklist

    near_dup_policy = policy.get("near_duplicate", {})
    if near_dup_policy.get("enabled", True):
        bands = bands_for_norm_key(norm_key(views.norm_text))
        if bands is not None:
            match = find_near_dup(db, tenant.id, bands)
            if match is not None:
                signature, distance = match
                signals.append(
                    Signal(
                        "l1_5_dedup",
                        "near_dup",
                        "REVIEW",
                        "spam",
                        f"hamming {distance}",
                        {
                            "neighbor_source": signature.source,
                            "distance": distance,
                            "neighbor_event_id": str(signature.event_id),
                        },
                    )
                )

    burst = policy.get("burst", {})
    if burst.get("enabled") and event.author_key:
        window = int(burst.get("window_minutes", 10))
        limit = int(burst.get("max_per_window", 3))
        count = count_author_events(db, tenant.id, event.author_key, window)
        if count >= limit:
            signals.append(
                Signal(
                    "l1_5_dedup",
                    "burst",
                    "REVIEW",
                    "spam",
                    f"{count} items in {window}m",
                    {"count": count},
                )
            )

    plan.signals_pre = signals
    return plan


def preview(
    db: Session, backend: ModelBackend | None, tenant_id: UUID, text: str, rating: int | None
) -> dict:
    """Run every layer for one text and return the trace, without writing events or decisions."""
    tenant = db.get(Tenant, tenant_id)
    if tenant is None:
        raise LookupError("tenant missing")
    policy = merge_policy(tenant.policy)
    views = build_views(text)
    rule_specs = _rule_specs(db, tenant.id)
    evidence, contact_signals = contact_evidence(views, rule_specs)
    blacklist = blacklist_signals(views, rule_specs)
    blacklisted_hide = any(signal.severity == "HIDE" for signal in blacklist)

    scores = None
    if backend is not None and not views.is_empty and not blacklisted_hide:
        try:
            scores = backend.predict([views.model_text])[0].as_dict()
        except Exception as exc:
            logger.warning("dry-run model failure: %s", type(exc).__name__)

    if blacklisted_hide:
        hide_signal = next(s for s in blacklist if s.severity == "HIDE")
        result = Result(
            decision="HIDE",
            labels=[hide_signal.label] if hide_signal.label else [],
            layer=LAYER_RULES,
            signals=blacklist,
        )
    else:
        result = decide(views, evidence, contact_signals + blacklist, scores, rating, policy)

    return {
        "decision": result.decision,
        "labels": result.labels,
        "layer": result.layer,
        "p_toxic": result.p_toxic,
        "p_spam": result.p_spam,
        "scores": scores,
        "reasons": result.reasons(),
        "evidence": evidence.as_dict(),
        "thresholds": result.thresholds,
        "text_hash": views.text_hash,
        "norm_hash": views.norm_hash,
        "is_empty": views.is_empty,
        "policy_version": tenant.policy_version,
        "model_version": backend.version if backend is not None else None,
    }


def _review_state(decision: str) -> str:
    if decision == "APPROVE":
        return "none"
    return "pending"


def _persist(
    db: Session,
    plan: Plan,
    result: Result,
    backend: ModelBackend | None,
    explain_rows: list[dict] | None = None,
) -> None:
    event = db.get(Event, plan.event_id)
    if event is None:
        return
    shadow = plan.policy.get("mode") == "shadow"
    db.add(
        Decision(
            event_id=event.id,
            tenant_id=event.tenant_id,
            decision=result.decision,
            labels=result.labels,
            p_toxic=result.p_toxic,
            p_spam=result.p_spam,
            layer=result.layer,
            reasons=result.reasons(),
            evidence=plan.evidence.as_dict(),
            thresholds=result.thresholds or None,
            explain=explain_rows or None,
            shadow=shadow,
            policy_version=plan.policy_version,
            model_version=backend.version if backend is not None else None,
            latency_ms=int((time.monotonic() - plan.started) * 1000),
        )
    )
    event.status = "done"
    event.review_state = _review_state(result.decision)
    event.error = None

    if (
        result.decision == "HIDE"
        and plan.policy.get("mode") == "active"
        and not shadow
        and plan.channel_type != "simulator"
    ):
        db.add(
            Action(
                tenant_id=event.tenant_id,
                event_id=event.id,
                channel_id=event.channel_id,
                type="hide",
                status="pending",
                next_attempt_at=datetime.now(UTC),
            )
        )

    if result.decision == "HIDE" and not shadow:
        _write_signature(db, event, plan)


def _write_signature(db: Session, event: Event, plan: Plan) -> None:
    """Store the SimHash bands of an auto-hidden text, once per event (docs/03 §L1.5)."""
    existing = db.scalar(
        select(SpamSignature).where(
            SpamSignature.tenant_id == event.tenant_id, SpamSignature.event_id == event.id
        )
    )
    if existing is not None:
        return
    bands = bands_for_norm_key(norm_key(plan.views.norm_text))
    if bands is None:
        return
    db.add(
        SpamSignature(
            tenant_id=event.tenant_id,
            event_id=event.id,
            simhash=bands["simhash"],
            band0=bands["band0"],
            band1=bands["band1"],
            band2=bands["band2"],
            band3=bands["band3"],
            source="model_hide",
        )
    )


def _backlog_count(session_factory: sessionmaker) -> int:
    with session_factory() as db:
        pending = db.scalar(
            select(func.count())
            .select_from(Event)
            .where(Event.status.in_(("queued", "processing")))
        )
    return int(pending or 0)


def _explanations(
    session_factory: sessionmaker,
    items: list[tuple[Plan, Result]],
    backend: ModelBackend | None,
) -> dict[UUID, list[dict]]:
    """Occlusion explanations for REVIEW/HIDE items, skipped when disabled or backlogged."""
    if backend is None or not items:
        return {}
    flagged = [
        (plan, result)
        for plan, result in items
        if result.decision in ("REVIEW", "HIDE") and result.labels
    ]
    if not flagged:
        return {}
    backlog = _backlog_count(session_factory)
    if not should_explain(settings.EXPLAIN_ENABLED, backlog, settings.EXPLAIN_MAX_BACKLOG):
        return {}
    rows: dict[UUID, list[dict]] = {}
    try:
        found_rows = explain_batch(
            backend,
            [(plan.views.model_text, list(result.labels)) for plan, result in flagged],
        )
    except Exception as exc:  # explanation is advisory, never fail the event
        logger.warning("explain failed for batch: %s", type(exc).__name__)
        return {}
    for (plan, _result), found in zip(flagged, found_rows, strict=True):
        if found:
            rows[plan.event_id] = found
    return rows


def _mark_failure(session_factory: sessionmaker, event_id: UUID, error: str) -> None:
    with session_factory() as db:
        event = db.get(Event, event_id)
        if event is None:
            return
        if event.attempts >= MAX_ATTEMPTS:
            event.status = "failed"
            event.error = error
        else:
            event.status = "queued"
        db.commit()


def process_batch(
    session_factory: sessionmaker,
    backend: ModelBackend | None,
    worker_id: str,
    limit: int,
) -> int:
    """Claim a batch, score it in one model call, persist each decision. Returns the count."""
    with session_factory() as db:
        events = claim_batch(db, worker_id, limit)
    if not events:
        return 0

    plans: list[Plan] = []
    failures: list[UUID] = []
    with session_factory() as db:
        rules_by_tenant: dict[UUID, list[RuleSpec]] = {}
        for event in events:
            try:
                rule_specs = rules_by_tenant.get(event.tenant_id)
                if rule_specs is None:
                    rule_specs = _rule_specs(db, event.tenant_id)
                    rules_by_tenant[event.tenant_id] = rule_specs
                plans.append(build_plan(db, event, backend, rule_specs=rule_specs))
            except Exception as exc:  # per-event isolation
                logger.warning("plan failed for event %s: %s", event.id, type(exc).__name__)
                failures.append(event.id)

    survivors = [plan for plan in plans if plan.short_circuit is None]
    score_map: dict[UUID, dict[str, float]] = {}
    if survivors and backend is not None:
        try:
            scores = backend.predict([plan.views.model_text for plan in survivors])
            for plan, score in zip(survivors, scores, strict=True):
                score_map[plan.event_id] = score.as_dict()
        except Exception as exc:
            logger.warning("model inference failed: %s; continuing degraded", type(exc).__name__)

    decided: list[tuple[Plan, Result]] = []
    for plan in plans:
        try:
            if plan.short_circuit is not None:
                result = plan.short_circuit
            else:
                result = decide(
                    plan.views,
                    plan.evidence,
                    plan.signals_pre,
                    score_map.get(plan.event_id),
                    plan.rating,
                    plan.policy,
                )
            decided.append((plan, result))
        except Exception as exc:
            logger.warning("decide failed for event %s: %s", plan.event_id, type(exc).__name__)
            failures.append(plan.event_id)

    explanations = _explanations(session_factory, decided, backend)

    processed = 0
    with session_factory() as db:
        for plan, result in decided:
            try:
                with db.begin_nested():
                    _persist(db, plan, result, backend, explanations.get(plan.event_id))
                processed += 1
            except Exception as exc:
                logger.warning("persist failed for event %s: %s", plan.event_id, type(exc).__name__)
                failures.append(plan.event_id)
        db.commit()

    for event_id in failures:
        try:
            _mark_failure(session_factory, event_id, "pipeline_error")
        except Exception as exc:
            logger.error("could not record failure for %s: %s", event_id, type(exc).__name__)
    return processed
