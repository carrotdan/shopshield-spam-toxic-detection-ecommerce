from typing import Any

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.core.errors import not_found
from app.db.models import Decision, Event, Tenant
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.moderation.constants import LAYER_MEMORY
from app.moderation.decide import decide
from app.moderation.policy import merge_policy, validate_policy
from app.moderation.types import Evidence, Signal, Views

router = APIRouter(prefix="/v1/policy", tags=["policy"])

SIMULATE_LIMIT = 2000
# Signals that `decide()` adds itself; they must not be fed back in as inputs.
DECIDE_ONLY_CODES = {
    "model_toxic",
    "model_spam",
    "low_rating_guard",
    "mode_review_only",
    "degraded_no_model",
    "empty_text",
}
# Burst and near-duplicate arrive as REVIEW evidence and are upgraded by `decide()`.
BASE_REVIEW_CODES = {"burst", "near_dup"}


class SimulateBody(BaseModel):
    policy: dict[str, Any]
    limit: int = Field(default=SIMULATE_LIMIT, ge=1, le=SIMULATE_LIMIT)


def _tenant(db: Session, principal: Principal) -> Tenant:
    tenant = db.get(Tenant, principal.tenant_id) if principal.tenant_id else None
    if tenant is None:
        raise not_found("Tenant not found")
    return tenant


@router.get("")
def get_policy(
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    tenant = _tenant(db, principal)
    return {"policy": merge_policy(tenant.policy), "policy_version": tenant.policy_version}


@router.put("")
def put_policy(
    policy: dict[str, Any] = Body(...),
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    validated = validate_policy(policy)
    tenant = _tenant(db, principal)
    tenant.policy_version += 1
    validated["version"] = tenant.policy_version
    tenant.policy = validated
    write_audit(
        db,
        action="policy.update",
        user_id=principal.user_id,
        tenant_id=tenant.id,
        entity="tenant",
        entity_id=tenant.id,
        meta={"policy_version": tenant.policy_version},
    )
    db.commit()
    db.refresh(tenant)
    return {"policy": tenant.policy, "policy_version": tenant.policy_version}


def _replay_signals(reasons: list[dict] | None) -> list[Signal]:
    """Rebuild the pre-model signals from the stored reasons."""
    signals: list[Signal] = []
    for reason in reasons or []:
        code = reason.get("code")
        if not code or code in DECIDE_ONLY_CODES or reason.get("layer") == "l2_model":
            continue
        severity = reason.get("severity") or "REVIEW"
        if code in BASE_REVIEW_CODES:
            severity = "REVIEW"
        signals.append(
            Signal(
                layer=reason.get("layer") or "l1_rules",
                code=code,
                severity=severity,
                label=reason.get("label"),
                detail=reason.get("detail") or "",
                meta=reason.get("meta") or {},
            )
        )
    return signals


def _replay_decision(decision: Decision, rating: int | None, policy: dict) -> str:
    """Recompute one stored decision from its scores and evidence with a candidate policy."""
    evidence_data = decision.evidence or {}
    evidence = Evidence(
        **{key: bool(evidence_data.get(key)) for key in Evidence.__dataclass_fields__}
    )
    scores = None
    if decision.p_toxic is not None and decision.p_spam is not None:
        scores = {"toxic": float(decision.p_toxic), "spam": float(decision.p_spam)}
    views = Views(
        raw="",
        model_text="",
        norm_text="",
        norm_text_compact="",
        text_hash="",
        norm_hash="",
        norm_key="",
        is_empty=False,
        accent_text="",
    )
    result = decide(views, evidence, _replay_signals(decision.reasons), scores, rating, policy)
    return result.decision


@router.post("/simulate")
def simulate_policy(
    body: SimulateBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    """Recompute the last N decisions with a candidate policy (docs/05). No writes."""
    candidate = validate_policy(body.policy)
    tenant = _tenant(db, principal)

    rows = db.scalars(
        select(Decision)
        .where(Decision.tenant_id == principal.tenant_id)
        .order_by(Decision.created_at.desc())
        .limit(body.limit)
    ).all()

    newest: dict = {}
    for row in rows:
        newest.setdefault(row.event_id, row)

    ratings = dict(
        db.execute(
            select(Event.id, Event.rating).where(
                Event.tenant_id == principal.tenant_id, Event.id.in_(list(newest))
            )
        ).all()
    )

    counts: dict[str, int] = {"APPROVE": 0, "REVIEW": 0, "HIDE": 0}
    current_counts: dict[str, int] = {"APPROVE": 0, "REVIEW": 0, "HIDE": 0}
    flips: dict[str, int] = {}
    skipped = 0
    for event_id, row in newest.items():
        current_counts[row.decision] = current_counts.get(row.decision, 0) + 1
        if row.layer == LAYER_MEMORY:
            skipped += 1
            counts[row.decision] = counts.get(row.decision, 0) + 1
            continue
        try:
            decided = _replay_decision(row, ratings.get(event_id), candidate)
        except Exception:
            skipped += 1
            counts[row.decision] = counts.get(row.decision, 0) + 1
            continue
        counts[decided] = counts.get(decided, 0) + 1
        if decided != row.decision:
            key = f"{row.decision}->{decided}"
            flips[key] = flips.get(key, 0) + 1

    return {
        "items": len(newest),
        "skipped": skipped,
        "counts": counts,
        "current_counts": current_counts,
        "flips": flips,
        "changed": sum(flips.values()),
        "policy_version": tenant.policy_version,
    }
