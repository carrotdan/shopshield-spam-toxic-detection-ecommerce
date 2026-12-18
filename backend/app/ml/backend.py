"""Model backend contract (docs/04 §Backend interface)."""

import logging
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

from app.config import settings

logger = logging.getLogger("shopshield.ml")


@dataclass(frozen=True)
class Scores:
    p_toxic: float
    p_spam: float

    def as_dict(self) -> dict[str, float]:
        return {"toxic": self.p_toxic, "spam": self.p_spam}


@runtime_checkable
class ModelBackend(Protocol):
    name: str
    version: str
    device: str
    max_length: int

    def predict(self, texts: list[str]) -> list[Scores]: ...

    def occlusion_scores(
        self, text: str, label: Literal["toxic", "spam"]
    ) -> list[tuple[int, int, float]]: ...

    def health(self) -> dict: ...


def get_backend() -> ModelBackend | None:
    """Pick the backend from `MODEL_BACKEND`. `None` means degraded mode."""
    choice = (settings.MODEL_BACKEND or "torch").lower()
    if choice == "dummy":
        from app.ml.dummy_backend import DummyBackend

        return DummyBackend()
    try:
        from app.ml.torch_backend import TorchBackend
    except ImportError:
        logger.warning("torch is not installed; running degraded")
        return None

    backend = TorchBackend(settings.MODEL_DIR)
    health = backend.health()
    if not health.get("loaded"):
        logger.warning("model degraded: %s", health.get("reason"))
        return None
    logger.info("model loaded: version=%s device=%s", health["version"], health["device"])
    return backend
