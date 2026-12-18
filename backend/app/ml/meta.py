"""`model_meta.json` validation (docs/04 §Model directory contract).

A model is only loaded when its meta is complete and safe: the preprocessing id must match
the serving code and the head must be one of the two known shapes.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

SUPPORTED_PREPROCESS = ("clean_text_v1",)
SUPPORTED_HEADS = ("multilabel2", "softmax4")
IGNORED_MISSING_PREFIXES = ("pooler.",)
META_FILENAME = "model_meta.json"


class ModelLoadError(RuntimeError):
    """Raised when a model directory must not be used."""


@dataclass(frozen=True)
class ModelMeta:
    version: str
    arch: str
    head_type: str
    label_order: list[str]
    max_length: int
    preprocess: str
    temperature: dict[str, float]
    thresholds: dict[str, dict[str, float]] | None = None
    data_split_id: str | None = None
    needs_word_segmentation: bool = False
    uncalibrated: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def labels(self) -> list[str]:
        return list(self.label_order)


def _require(payload: dict, name: str, kind: type) -> object:
    if name not in payload:
        raise ModelLoadError(f"model_meta is missing '{name}'")
    value = payload[name]
    if not isinstance(value, kind):
        raise ModelLoadError(f"model_meta.{name} must be {kind.__name__}")
    return value


def parse_meta(payload: dict) -> ModelMeta:
    version = str(_require(payload, "version", str))
    arch = str(payload.get("arch", ""))
    head_type = str(_require(payload, "head_type", str))
    if head_type not in SUPPORTED_HEADS:
        raise ModelLoadError(f"unsupported head_type '{head_type}'")

    label_order = _require(payload, "label_order", list)
    label_order = [str(label) for label in label_order]
    expected = (
        ["normal", "toxic", "spam", "toxic_spam"] if head_type == "softmax4" else ["toxic", "spam"]
    )
    if sorted(label_order) != sorted(expected):
        raise ModelLoadError(f"label_order must be {expected} for {head_type}")

    max_length = _require(payload, "max_length", int)
    if not 1 <= max_length <= 512:
        raise ModelLoadError("model_meta.max_length must be 1..512")

    preprocess = str(_require(payload, "preprocess", str))
    if preprocess not in SUPPORTED_PREPROCESS:
        raise ModelLoadError(f"unsupported preprocess '{preprocess}'")

    raw_temperature = payload.get("temperature", 1.0)
    temperature: dict[str, float] = {}
    if isinstance(raw_temperature, dict):
        temperature = {str(key): float(value) for key, value in raw_temperature.items()}
    else:
        value = float(raw_temperature)
        temperature = {label: value for label in ("toxic", "spam")}
    if any(value <= 0 for value in temperature.values()):
        raise ModelLoadError("model_meta.temperature must be > 0")

    thresholds = payload.get("thresholds")
    if thresholds is not None:
        if not isinstance(thresholds, dict):
            raise ModelLoadError("model_meta.thresholds must be an object")
        for label in ("toxic", "spam"):
            section = thresholds.get(label) or {}
            try:
                review = float(section["review"])
                hide = float(section["hide"])
            except (KeyError, TypeError, ValueError):
                raise ModelLoadError(
                    f"model_meta.thresholds.{label} needs review and hide"
                ) from None
            if not 0.0 < review < hide <= 1.0:
                raise ModelLoadError(f"model_meta.thresholds.{label} must satisfy 0<review<hide<=1")

    return ModelMeta(
        version=version,
        arch=arch,
        head_type=head_type,
        label_order=label_order,
        max_length=max_length,
        preprocess=preprocess,
        temperature=temperature,
        thresholds=thresholds,
        data_split_id=payload.get("data_split_id"),
        needs_word_segmentation=bool(payload.get("needs_word_segmentation", False)),
        uncalibrated=bool(payload.get("uncalibrated", False)),
        extra=payload,
    )


def load_meta(model_dir: str | Path) -> ModelMeta:
    path = Path(model_dir) / META_FILENAME
    if not path.is_file():
        raise ModelLoadError(f"{META_FILENAME} not found in {model_dir}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ModelLoadError(f"{META_FILENAME} is not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ModelLoadError(f"{META_FILENAME} must contain an object")
    return parse_meta(payload)


def check_loading_info(missing_keys: list[str], unexpected_keys: list[str]) -> None:
    """Refuse a load that would leave randomly initialised weights (docs/04)."""
    relevant = [key for key in missing_keys if not key.startswith(IGNORED_MISSING_PREFIXES)]
    if relevant:
        raise ModelLoadError(f"missing weights: {', '.join(sorted(relevant)[:5])}")
    if unexpected_keys:
        raise ModelLoadError(f"unexpected weights: {', '.join(sorted(unexpected_keys)[:5])}")
