"""Pure decision function (docs/03 §Decision algorithm). No DB, no model, no clock."""

from app.moderation.constants import (
    FLOOR_HIDE,
    FLOOR_REVIEW,
    LAYER_EMPTY,
    LAYER_MEMORY,
    LAYER_MODEL,
    LAYER_ORDER,
    LAYER_RULES,
    SPAM_HIDE_DELTA,
    SPAM_REVIEW_DELTA,
    TOXIC_REVIEW_DELTA,
)
from app.moderation.types import SEV, Decision, Evidence, Result, Signal, Views, max_sev

BURST_CODE = "burst"
NEAR_DUP_CODE = "near_dup"


def adjusted_thresholds(thresholds: dict, evidence: Evidence, label: str) -> tuple[float, float]:
    """Apply docs/03 §Evidence adjustments, then the floors."""
    review = float(thresholds["review"])
    hide = float(thresholds["hide"])
    if label == "spam" and (evidence.phone or evidence.url):
        review += SPAM_REVIEW_DELTA
        hide += SPAM_HIDE_DELTA
    if label == "toxic" and evidence.lexicon_soft:
        review += TOXIC_REVIEW_DELTA

    review = max(FLOOR_REVIEW, review)
    hide = max(FLOOR_HIDE, hide)
    if hide <= review:
        hide = min(0.999, review + 0.05)
    return review, hide


def _upgrade(signals: list[Signal], code: str, severity: Decision) -> list[Signal]:
    return [
        Signal(s.layer, s.code, severity, s.label, s.detail, s.meta) if s.code == code else s
        for s in signals
    ]


def _layer_of(signals: list[Signal], final: Decision, has_scores: bool) -> str:
    if final == "APPROVE":
        if any(s.layer == LAYER_MEMORY for s in signals):
            return LAYER_MEMORY
        return LAYER_MODEL if has_scores else LAYER_EMPTY
    if not signals:
        return LAYER_MODEL if has_scores else LAYER_EMPTY
    candidates = [s for s in signals if s.severity == final] or signals
    order = {layer: index for index, layer in enumerate(LAYER_ORDER)}
    return min(candidates, key=lambda s: order.get(s.layer, len(LAYER_ORDER))).layer


def decide(
    views: Views,
    evidence: Evidence,
    signals_pre: list[Signal],
    scores: dict[str, float] | None,
    rating: int | None,
    policy: dict,
) -> Result:
    if views.is_empty:
        return Result(
            decision="APPROVE",
            labels=[],
            layer=LAYER_EMPTY,
            signals=[Signal(LAYER_EMPTY, "empty_text", "APPROVE", None, "empty text")],
        )

    signals = list(signals_pre)
    thresholds: dict = {}

    if scores is not None:
        for label in ("toxic", "spam"):
            review, hide = adjusted_thresholds(policy[label], evidence, label)
            thresholds[label] = {"review": review, "hide": hide}
            probability = float(scores[label])
            if probability >= hide:
                signals.append(
                    Signal(
                        LAYER_MODEL,
                        f"model_{label}",
                        "HIDE",
                        label,
                        f"p={probability:.3f}>={hide:.2f}",
                    )
                )
            elif probability >= review:
                signals.append(
                    Signal(
                        LAYER_MODEL,
                        f"model_{label}",
                        "REVIEW",
                        label,
                        f"p={probability:.3f}>={review:.2f}",
                        {"threshold": review},
                    )
                )
    elif (evidence.phone or evidence.url) and policy.get("contact_info", {}).get("enabled"):
        signals.append(
            Signal(
                LAYER_RULES,
                "degraded_no_model",
                "REVIEW",
                "spam",
                "contact evidence, model unavailable",
            )
        )

    # Combination rules, in the documented order.
    spam_evidence = [
        s for s in signals if s.label == "spam" and s.code not in (BURST_CODE, NEAR_DUP_CODE)
    ]
    spam_severity = max_sev(spam_evidence)
    if any(s.code == BURST_CODE for s in signals) and SEV[spam_severity] >= SEV["REVIEW"]:
        signals = _upgrade(signals, BURST_CODE, "HIDE")
    near_dup = [s for s in signals if s.code == NEAR_DUP_CODE]
    if near_dup:
        confirmed = any(s.meta.get("neighbor_source") == "moderator_confirmed" for s in near_dup)
        if confirmed or SEV[spam_severity] >= SEV["REVIEW"]:
            signals = _upgrade(signals, NEAR_DUP_CODE, "HIDE")

    final: Decision = max_sev(signals)

    # Guards: they can only downgrade a HIDE to REVIEW.
    guard = policy.get("protect_low_rating", {})
    if (
        final == "HIDE"
        and guard.get("enabled")
        and rating is not None
        and rating <= int(guard.get("max_rating", 2))
    ):
        hide_causes = [s for s in signals if s.severity == "HIDE"]
        toxic_score = float(scores["toxic"]) if scores else 0.0
        if (
            hide_causes
            and all(s.code == "model_toxic" for s in hide_causes)
            and toxic_score < float(guard.get("toxic_hide_min", 0.99))
        ):
            final = "REVIEW"
            signals.append(
                Signal(LAYER_MODEL, "low_rating_guard", "REVIEW", None, f"rating={rating}")
            )

    if final == "HIDE" and policy.get("mode") == "review_only":
        final = "REVIEW"
        signals.append(Signal(LAYER_MODEL, "mode_review_only", "REVIEW", None, "mode review_only"))

    labels = sorted({s.label for s in signals if s.label and s.severity != "APPROVE"})
    layer = _layer_of(signals, final, scores is not None)
    return Result(
        decision=final,
        labels=labels,
        layer=layer,
        signals=signals,
        p_toxic=float(scores["toxic"]) if scores else None,
        p_spam=float(scores["spam"]) if scores else None,
        thresholds=thresholds,
    )
