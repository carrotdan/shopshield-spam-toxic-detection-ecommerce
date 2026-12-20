"""L0: build the two text views of docs/03.

`model_text` comes from `clean_text_v1` and is the ONLY text the model may see.
`norm_text` / `norm_text_compact` are for rules, lexicons and duplicate lookup.
"""

import hashlib
import html
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml
from bs4 import BeautifulSoup

from app.moderation.patterns import URL_RE
from app.moderation.types import Views

LEXICON_DIR = Path(__file__).parent / "lexicons"
MODEL_TEXT_MAX = 3000

_OBFUSCATED_SEPARATORS = re.compile(r"(?<![\w])(?:[^\W\d_][.\-_*])+[^\W\d_]+(?![\w])")
_OBFUSCATED_SPACED = re.compile(r"(?<![\w])(?:[^\W\d_]\s){2,}[^\W\d_]+(?![\w])")
_LEET_MAP = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"})
_PUNCT_RE = re.compile(r"[^\w\s]")
_DIGIT_RUN_RE = re.compile(r"\d+")
_WS_RE = re.compile(r"\s+")


def strip_html(text: str) -> str:
    """WooCommerce returns HTML: take the text, then decode entities."""
    soup = BeautifulSoup(text or "", "html.parser")
    return html.unescape(soup.get_text(" "))


def clean_text_v1(text: str) -> str:
    """MUST equal the training notebook's `clean_text` (docs/03 §L0)."""
    text = strip_html(text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text)
    text = text.replace("\r", "\n").replace("\t", " ")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"([!?.,])\1{4,}", r"\1\1\1", text)
    return text.strip()[:MODEL_TEXT_MAX]


def fold(text: str) -> str:
    """Lowercase, strip accents, `đ` -> `d`."""
    text = text.lower()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.replace("đ", "d")


def _accent_view(text: str) -> str:
    """Lowercase and keep Vietnamese diacritics; undo letter padding and obfuscation.

    Used by the blacklist for plain patterns that contain diacritics, so `cặc`
    matches `Cặc` and `c.ặ.c` without also matching `các`.
    """
    lowered = unicodedata.normalize("NFC", text).lower()
    joined = _join_obfuscated(lowered)
    return _WS_RE.sub(" ", _collapse_repeats(joined, 1)).strip()


def _join_obfuscated(text: str) -> str:
    text = _OBFUSCATED_SEPARATORS.sub(lambda m: re.sub(r"[.\-_*]", "", m.group(0)), text)
    return _OBFUSCATED_SPACED.sub(lambda m: re.sub(r"\s+", "", m.group(0)), text)


def _deleet(text: str) -> str:
    out = []
    for token in text.split(" "):
        letters = sum(ch.isalpha() for ch in token)
        digits = sum(ch.isdigit() for ch in token)
        if letters >= 2 and 1 <= digits <= 2:
            out.append(token.translate(_LEET_MAP))
        else:
            out.append(token)
    return " ".join(out)


def _collapse_repeats(text: str, keep: int) -> str:
    return re.sub(r"(.)\1{2,}", lambda m: m.group(1) * keep, text)


@lru_cache(maxsize=1)
def teencode_map() -> dict[str, str]:
    with (LEXICON_DIR / "teencode_vi.yaml").open(encoding="utf-8") as handle:
        return {str(key): str(value) for key, value in (yaml.safe_load(handle) or {}).items()}


@lru_cache(maxsize=1)
def toxic_soft_terms() -> tuple[str, ...]:
    with (LEXICON_DIR / "toxic_soft_vi.yaml").open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return tuple(str(term) for term in data.get("terms", []))


def _apply_teencode(text: str) -> str:
    mapping = teencode_map()
    return " ".join(mapping.get(token, token) for token in text.split(" "))


def norm_key(norm_text: str) -> str:
    """URLs -> URL, digit runs -> 0, punctuation -> space (data-pipeline definition)."""
    text = URL_RE.sub("URL", norm_text)
    text = _DIGIT_RUN_RE.sub("0", text)
    text = _PUNCT_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def build_views(raw: str, model_text: str | None = None) -> Views:
    """Build both views from the raw text (or from a precomputed `model_text`)."""
    raw = raw or ""
    if model_text is None:
        model_text = clean_text_v1(raw)

    folded = _join_obfuscated(fold(model_text))
    folded = _deleet(folded)
    norm_text = _WS_RE.sub(" ", _apply_teencode(_collapse_repeats(folded, 2))).strip()
    compact = _WS_RE.sub(" ", _apply_teencode(_collapse_repeats(folded, 1))).strip()
    accent_text = _accent_view(model_text)
    key = norm_key(norm_text)

    return Views(
        raw=raw,
        model_text=model_text,
        norm_text=norm_text,
        norm_text_compact=compact,
        accent_text=accent_text,
        text_hash=_sha1(model_text.lower()),
        norm_hash=_sha1(key),
        norm_key=key,
        is_empty=sum(ch.isalnum() for ch in norm_text) < 2,
    )


def normalize(raw: str) -> Views:
    return build_views(raw)
