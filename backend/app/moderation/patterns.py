"""Regexes from docs/03 §L1, plus the whitelist helpers that use them."""

import re

PHONE_RE = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9}(?!\d)")
URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w\-]+\.(?:com|vn|net|me|ly|xyz|shop)\b")
KEYWORD_RE = re.compile(r"\b(?:zalo|zl|telegram|tele|inbox|ib|hotline|lien he|lh)\b")
