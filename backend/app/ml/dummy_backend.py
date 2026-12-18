"""Deterministic dev/test backends (docs/04)."""

import re
from typing import Literal

from app.ml.backend import Scores
from app.moderation.normalize import normalize, toxic_soft_terms
from app.moderation.patterns import PHONE_RE, URL_RE


class DummyBackend:
    """`p_spam` 0.9 when the text has a phone/URL, else 0.05; same idea for toxic."""

    name = "dummy"
    version = "dummy-0"
    device = "cpu"
    max_length = 256

    def predict(self, texts: list[str]) -> list[Scores]:
        return [self._score_one(text) for text in texts]

    def _score_one(self, text: str) -> Scores:
        p_spam = 0.9 if PHONE_RE.search(text) or URL_RE.search(text) else 0.05
        folded = normalize(text).norm_text
        p_toxic = (
            0.9
            if any(
                re.search(rf"(?<!\w){re.escape(term)}(?!\w)", folded) for term in toxic_soft_terms()
            )
            else 0.05
        )
        return Scores(p_toxic=p_toxic, p_spam=p_spam)

    def occlusion_scores(
        self, text: str, label: Literal["toxic", "spam"]
    ) -> list[tuple[int, int, float]]:
        from app.ml.explain import occlusion_scores

        return occlusion_scores(self, text, label)

    def health(self) -> dict:
        return {
            "backend": self.name,
            "version": self.version,
            "device": self.device,
            "loaded": True,
        }


class FixedScoresBackend:
    """Tests inject `text -> Scores`; anything else gets `default`."""

    name = "fixed"
    version = "fixed-0"
    device = "cpu"
    max_length = 256

    def __init__(self, scores: dict[str, Scores], default: Scores | None = None) -> None:
        self._scores = scores
        self._default = default or Scores(p_toxic=0.05, p_spam=0.05)

    def predict(self, texts: list[str]) -> list[Scores]:
        return [self._scores.get(text, self._default) for text in texts]

    def occlusion_scores(
        self, text: str, label: Literal["toxic", "spam"]
    ) -> list[tuple[int, int, float]]:
        from app.ml.explain import occlusion_scores

        return occlusion_scores(self, text, label)

    def health(self) -> dict:
        return {
            "backend": self.name,
            "version": self.version,
            "device": self.device,
            "loaded": True,
        }
