"""Tenant policy: defaults (docs/03 §Default policy), merge and validation."""

import copy

from app.core.errors import validation_error

DEFAULT_POLICY: dict = {
    "version": 1,
    "mode": "active",
    "toxic": {"review": 0.60, "hide": 0.95},
    "spam": {"review": 0.60, "hide": 0.95},
    "contact_info": {"enabled": True},
    "protect_low_rating": {"enabled": True, "max_rating": 2, "toxic_hide_min": 0.99},
    "near_duplicate": {"enabled": True},
    "burst": {"enabled": True, "max_per_window": 3, "window_minutes": 10},
}

MODES = ("active", "shadow", "review_only")


def default_policy() -> dict:
    return copy.deepcopy(DEFAULT_POLICY)


def new_tenant_policy() -> dict:
    """Default policy for a new tenant, with thresholds seeded from `model_meta.json`."""
    from app.config import settings
    from app.ml.meta import ModelLoadError, load_meta

    policy = default_policy()
    try:
        meta = load_meta(settings.MODEL_DIR)
    except (ModelLoadError, OSError):
        return policy
    if not meta.thresholds:
        return policy
    for label in ("toxic", "spam"):
        section = meta.thresholds.get(label) or {}
        review = max(0.5, float(section.get("review", 0.0)))
        hide = float(section.get("hide", 0.0))
        if review < hide <= 0.999:
            policy[label] = {"review": review, "hide": hide}
    return policy


def _merge(base: dict, override: dict) -> dict:
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def merge_policy(stored: dict | None) -> dict:
    """Fill missing keys from the default policy, so the pipeline never reads a half policy."""
    return _merge(DEFAULT_POLICY, stored or {})


def _thresholds(policy: dict, label: str) -> tuple[float, float]:
    section = policy.get(label)
    if not isinstance(section, dict):
        raise validation_error(f"policy.{label} must be an object")
    try:
        review = float(section["review"])
        hide = float(section["hide"])
    except (KeyError, TypeError, ValueError):
        raise validation_error(f"policy.{label} needs numeric review and hide") from None
    if not (0.5 <= review < hide <= 0.999):
        raise validation_error(
            f"policy.{label} must satisfy 0.5 <= review < hide <= 0.999",
            {"review": review, "hide": hide},
        )
    return review, hide


def validate_policy(policy: dict) -> dict:
    """Validate a full tenant policy and return the normalised copy."""
    if not isinstance(policy, dict) or not policy:
        raise validation_error("Policy must be a non-empty JSON object")

    merged = merge_policy(policy)
    if merged.get("mode") not in MODES:
        raise validation_error(f"policy.mode must be one of {', '.join(MODES)}")

    for label in ("toxic", "spam"):
        _thresholds(merged, label)

    contact = merged.get("contact_info")
    if not isinstance(contact, dict) or not isinstance(contact.get("enabled"), bool):
        raise validation_error("policy.contact_info.enabled must be a boolean")

    guard = merged.get("protect_low_rating")
    if not isinstance(guard, dict) or not isinstance(guard.get("enabled"), bool):
        raise validation_error("policy.protect_low_rating.enabled must be a boolean")
    try:
        max_rating = int(guard["max_rating"])
        toxic_hide_min = float(guard["toxic_hide_min"])
    except (KeyError, TypeError, ValueError):
        raise validation_error(
            "policy.protect_low_rating needs max_rating and toxic_hide_min"
        ) from None
    if not 1 <= max_rating <= 5:
        raise validation_error("policy.protect_low_rating.max_rating must be 1..5")
    if not 0.0 < toxic_hide_min <= 1.0:
        raise validation_error("policy.protect_low_rating.toxic_hide_min must be in (0, 1]")

    near_dup = merged.get("near_duplicate")
    if not isinstance(near_dup, dict) or not isinstance(near_dup.get("enabled"), bool):
        raise validation_error("policy.near_duplicate.enabled must be a boolean")

    burst = merged.get("burst")
    if not isinstance(burst, dict) or not isinstance(burst.get("enabled"), bool):
        raise validation_error("policy.burst.enabled must be a boolean")
    try:
        max_per_window = int(burst["max_per_window"])
        window_minutes = int(burst["window_minutes"])
    except (KeyError, TypeError, ValueError):
        raise validation_error("policy.burst needs max_per_window and window_minutes") from None
    if max_per_window < 1:
        raise validation_error("policy.burst.max_per_window must be >= 1")
    if window_minutes < 1:
        raise validation_error("policy.burst.window_minutes must be >= 1")

    return merged
