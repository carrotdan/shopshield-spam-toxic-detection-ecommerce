"""Fixed numbers from docs/03 §Evidence adjustments. Not tenant-configurable."""

# Contact evidence (phone or URL, not whitelisted) makes spam easier to flag.
SPAM_REVIEW_DELTA = -0.30
SPAM_HIDE_DELTA = -0.10
# Soft toxic lexicon evidence makes toxic easier to flag.
TOXIC_REVIEW_DELTA = -0.30

# Floors after adjustment.
FLOOR_REVIEW = 0.20
FLOOR_HIDE = 0.80

# Layer ids stored in decisions.layer (docs/03).
LAYER_EMPTY = "l0_empty"
LAYER_MEMORY = "l1_memory"
LAYER_RULES = "l1_rules"
LAYER_DEDUP = "l1_5_dedup"
LAYER_MODEL = "l2_model"

LAYER_ORDER = [LAYER_MEMORY, LAYER_RULES, LAYER_DEDUP, LAYER_MODEL]

# Closed set of reason codes (docs/03), shown in the UI.
REASON_CODES = {
    "empty_text",
    "moderator_override",
    "exact_dup_cache",
    "blacklist_hit",
    "contact_phone",
    "contact_url",
    "contact_keyword",
    "whitelist_exempt",
    "lexicon_soft",
    "near_dup",
    "burst",
    "model_toxic",
    "model_spam",
    "low_rating_guard",
    "mode_review_only",
    "degraded_no_model",
}

# Exact-text cache and near-duplicate windows.
EXACT_CACHE_DAYS = 7
SIGNATURE_DAYS = 30
