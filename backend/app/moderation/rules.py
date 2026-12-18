"""L1: contact evidence, tenant blacklist and whitelist handling (docs/03 §L1)."""

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from app.moderation.normalize import fold, toxic_soft_terms
from app.moderation.patterns import KEYWORD_RE, PHONE_RE, URL_RE
from app.moderation.types import Evidence, Signal, Views

MAX_PATTERN_LENGTH = 200
_GAP_RE = re.compile(r"(?<=\d)[\s.\-_*()]+(?=\d)")
_NESTED_QUANTIFIER_RE = re.compile(r"\([^)]*[+*][^)]*\)\s*(?:[+*]|\{\d*,\d*\})")


@dataclass(frozen=True)
class RuleSpec:
    kind: str
    pattern: str
    is_regex: bool = False
    action: str | None = None
    label: str | None = None


def is_safe_regex(pattern: str) -> bool:
    """Cheap ReDoS guard: reject nested quantifiers such as `(a+)+` on save."""
    if len(pattern) > MAX_PATTERN_LENGTH:
        return False
    if _NESTED_QUANTIFIER_RE.search(pattern):
        return False
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


def _compile(pattern: str, is_regex: bool) -> re.Pattern | None:
    try:
        return re.compile(pattern if is_regex else re.escape(pattern))
    except re.error:
        return None


def digits_glued(text: str) -> str:
    """Remove separators between digits so `0 9 0 1 ...` becomes `0901...`."""
    previous = None
    while previous != text:
        previous = text
        text = _GAP_RE.sub("", text)
    return text


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _host(url: str) -> str:
    candidate = url if "://" in url else f"http://{url}"
    try:
        host = urlparse(candidate).netloc.lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _normalize_phone_digits(digits: str) -> str:
    if len(digits) == 11 and digits.startswith("84"):
        return "0" + digits[2:]
    return digits


def _rule_digits(rule: RuleSpec) -> str:
    return _normalize_phone_digits(_digits(rule.pattern))


def contact_evidence(views: Views, rules: list[RuleSpec]) -> tuple[Evidence, list[Signal]]:
    """Flags plus the APPROVE-severity signals that explain them."""
    phones = {
        _normalize_phone_digits(_digits(m.group(0))) for m in PHONE_RE.finditer(views.model_text)
    }
    phones |= {
        _normalize_phone_digits(_digits(m.group(0)))
        for m in PHONE_RE.finditer(digits_glued(views.model_text))
    }
    urls = [(m.group(0), _host(m.group(0))) for m in URL_RE.finditer(views.model_text)]
    keywords = [(m.start(), m.end()) for m in KEYWORD_RE.finditer(views.norm_text)]

    whitelist_phones = {
        _rule_digits(rule)
        for rule in rules
        if rule.kind == "whitelist_phone" and _rule_digits(rule)
    }
    whitelist_domains = [
        fold(rule.pattern).strip().lstrip(".") for rule in rules if rule.kind == "whitelist_domain"
    ]
    whitelist_phrases = [
        (m.start(), m.end())
        for rule in rules
        if rule.kind == "whitelist_phrase"
        for m in re.finditer(re.escape(fold(rule.pattern).strip()), views.norm_text)
    ]

    removed = False

    kept_phones = set()
    for phone in phones:
        if phone in whitelist_phones:
            removed = True
            continue
        kept_phones.add(phone)

    kept_urls = []
    for url, host in urls:
        if any(host == domain or host.endswith("." + domain) for domain in whitelist_domains):
            removed = True
            continue
        kept_urls.append(url)

    kept_keywords = []
    for start, end in keywords:
        if any(p_start <= start and end <= p_end for p_start, p_end in whitelist_phrases):
            removed = True
            continue
        kept_keywords.append((start, end))

    evidence = Evidence(
        phone=bool(kept_phones),
        url=bool(kept_urls),
        keyword=bool(kept_keywords),
        lexicon_soft=lexicon_soft_hit(views),
        whitelisted_contact=removed,
    )

    signals: list[Signal] = []
    if evidence.phone:
        signals.append(Signal("l1_rules", "contact_phone", "APPROVE", "spam", "phone"))
    if evidence.url:
        signals.append(Signal("l1_rules", "contact_url", "APPROVE", "spam", "url"))
    if evidence.keyword:
        signals.append(Signal("l1_rules", "contact_keyword", "APPROVE", "spam", "keyword"))
    if evidence.whitelisted_contact:
        signals.append(
            Signal("l1_rules", "whitelist_exempt", "APPROVE", None, "whitelisted contact removed")
        )
    if evidence.lexicon_soft:
        signals.append(Signal("l1_rules", "lexicon_soft", "APPROVE", "toxic", "soft lexicon"))
    return evidence, signals


def lexicon_soft_hit(views: Views) -> bool:
    for term in toxic_soft_terms():
        for text in (views.norm_text, views.norm_text_compact):
            if re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text):
                return True
    return False


def blacklist_signals(views: Views, rules: list[RuleSpec]) -> list[Signal]:
    signals: list[Signal] = []
    for rule in rules:
        if rule.kind != "blacklist":
            continue
        pattern = _compile(rule.pattern, rule.is_regex)
        if pattern is None:
            continue
        if any(pattern.search(text) for text in (views.norm_text, views.norm_text_compact)):
            severity = "HIDE" if rule.action == "hide" else "REVIEW"
            label = rule.label if rule.label in ("toxic", "spam") else None
            signals.append(
                Signal(
                    "l1_rules",
                    "blacklist_hit",
                    severity,
                    label,
                    "tenant blacklist",
                    {"rule_id": None},
                )
            )
    return signals
