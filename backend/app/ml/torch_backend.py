"""Torch serving backend (docs/04 §Inference rules).

Loaded once per worker; dynamic padding, sorted sub-batches, fp16 on CUDA, one inference at a
time. Explanations (occlusion) live in `app.ml.explain`.
"""

import logging
import threading
from pathlib import Path
from typing import Literal

from app.config import settings
from app.ml.backend import Scores
from app.ml.meta import ModelLoadError, check_loading_info, load_meta
from app.ml.postprocess import scores_from_logits

logger = logging.getLogger("shopshield.ml")


def _pick_device(preference: str) -> str:
    import torch

    if preference == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if preference == "cuda" and not torch.cuda.is_available():
        return "cpu"
    return preference


class TorchBackend:
    name = "torch"

    def __init__(self, model_dir: str | Path, device: str | None = None) -> None:
        self.model_dir = Path(model_dir)
        self._lock = threading.Lock()
        self._loaded = False
        self._reason = ""
        self.meta = None
        self.device = _pick_device(device or settings.MODEL_DEVICE)
        self.max_length = 256
        self.version = "unloaded"
        self._model = None
        self._tokenizer = None
        self._use_fp16 = self.device == "cuda"
        try:
            self._load()
        except (ModelLoadError, OSError, ValueError, RuntimeError) as exc:
            self._reason = str(exc)
            logger.warning("model not loaded: %s", self._reason)

    # --- loading -----------------------------------------------------------

    def _load(self) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        meta = load_meta(self.model_dir)
        if meta.needs_word_segmentation:
            raise ModelLoadError("word segmentation models are not supported")

        self.meta = meta
        self.max_length = meta.max_length
        self.version = meta.version

        self._tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
        model, info = AutoModelForSequenceClassification.from_pretrained(
            str(self.model_dir), output_loading_info=True
        )
        check_loading_info(info.get("missing_keys", []), info.get("unexpected_keys", []))
        model.eval()
        model.to(self.device)
        self._model = model
        self._warmup(torch)
        self._loaded = True

    def _warmup(self, torch_module) -> None:
        with torch_module.inference_mode():
            batch = self._tokenizer(
                ["warm up"], return_tensors="pt", truncation=True, max_length=self.max_length
            )
            batch = {key: value.to(self.device) for key, value in batch.items()}
            self._forward(batch)

    # --- inference ---------------------------------------------------------

    def _forward(self, batch):
        import torch

        if self._use_fp16:
            with torch.autocast(device_type="cuda", dtype=torch.float16):
                return self._model(**batch).logits
        return self._model(**batch).logits

    def _logits_batch(self, texts: list[str]) -> list[list[float]]:
        import torch

        inputs = self._tokenizer(
            texts,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=self.max_length,
        )
        inputs = {key: value.to(self.device) for key, value in inputs.items()}
        with torch.inference_mode():
            logits = self._forward(inputs)
        return logits.float().cpu().tolist()

    def _score_batch(self, texts: list[str]) -> list[Scores]:
        scored: list[Scores] = []
        for row in self._logits_batch(texts):
            p_toxic, p_spam = scores_from_logits(
                row, self.meta.head_type, self.meta.label_order, self.meta.temperature
            )
            scored.append(Scores(p_toxic=round(p_toxic, 4), p_spam=round(p_spam, 4)))
        return scored

    def predict_logits(self, texts: list[str]) -> list[list[float]]:
        """Return raw model logits in input order (used for parity verification)."""
        if not self._loaded:
            raise RuntimeError("model backend is not loaded")
        if not texts:
            return []
        with self._lock:
            return self._logits_batch(texts)

    def predict(self, texts: list[str]) -> list[Scores]:
        import torch

        if not self._loaded:
            raise RuntimeError("model backend is not loaded")
        if not texts:
            return []

        with self._lock:
            lengths = [
                len(ids)
                for ids in self._tokenizer(
                    texts, truncation=True, max_length=self.max_length, add_special_tokens=True
                )["input_ids"]
            ]
            order = sorted(range(len(texts)), key=lambda index: lengths[index])

            results: list[Scores | None] = [None] * len(texts)
            sub_batch = max(1, settings.INFER_SUBBATCH)
            position = 0
            shrunk = False
            while position < len(order):
                chunk = order[position : position + sub_batch]
                try:
                    scored = self._score_batch([texts[index] for index in chunk])
                except RuntimeError as exc:
                    if "out of memory" in str(exc).lower() and not shrunk and sub_batch > 1:
                        sub_batch = max(1, sub_batch // 2)
                        shrunk = True
                        logger.warning("CUDA OOM; retrying with sub-batch %s", sub_batch)
                        torch.cuda.empty_cache()
                        continue
                    raise
                for index, score in zip(chunk, scored, strict=True):
                    results[index] = score
                position += len(chunk)
            return [score for score in results if score is not None]

    def count_tokens(self, texts: list[str]) -> int:
        encoded = self._tokenizer(
            texts, truncation=True, max_length=self.max_length, add_special_tokens=True
        )
        return sum(len(ids) for ids in encoded["input_ids"])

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
            "loaded": self._loaded,
            "reason": self._reason or None,
            "max_length": self.max_length,
        }
