from dataclasses import dataclass, field
from typing import Literal

Decision = Literal["APPROVE", "REVIEW", "HIDE"]
Label = Literal["toxic", "spam"]

SEV: dict[str, int] = {"APPROVE": 0, "REVIEW": 1, "HIDE": 2}
SEV_NAME: dict[int, str] = {0: "APPROVE", 1: "REVIEW", 2: "HIDE"}


@dataclass(frozen=True)
class Signal:
    layer: str
    code: str
    severity: Decision
    label: Label | None
    detail: str
    meta: dict = field(default_factory=dict)

    def as_reason(self) -> dict:
        payload = {
            "code": self.code,
            "label": self.label,
            "severity": self.severity,
            "detail": self.detail,
        }
        if self.meta:
            payload["meta"] = self.meta
        return payload


def max_sev(signals: list[Signal]) -> Decision:
    if not signals:
        return "APPROVE"
    return SEV_NAME[max(SEV[s.severity] for s in signals)]


@dataclass(frozen=True)
class Views:
    raw: str
    model_text: str
    norm_text: str
    norm_text_compact: str
    text_hash: str
    norm_hash: str
    norm_key: str
    is_empty: bool
    accent_text: str = ""


@dataclass(frozen=True)
class Evidence:
    phone: bool = False
    url: bool = False
    keyword: bool = False
    lexicon_soft: bool = False
    whitelisted_contact: bool = False

    def as_dict(self) -> dict:
        return {
            "phone": self.phone,
            "url": self.url,
            "keyword": self.keyword,
            "lexicon_soft": self.lexicon_soft,
            "whitelisted_contact": self.whitelisted_contact,
        }


@dataclass
class Result:
    decision: Decision
    labels: list[Label]
    layer: str
    signals: list[Signal]
    p_toxic: float | None = None
    p_spam: float | None = None
    # Thresholds actually used, per label: {"toxic": {"review": .., "hide": ..}}.
    thresholds: dict = field(default_factory=dict)

    def reasons(self) -> list[dict]:
        return [s.as_reason() for s in self.signals]

    def has_code(self, code: str) -> bool:
        return any(s.code == code for s in self.signals)
