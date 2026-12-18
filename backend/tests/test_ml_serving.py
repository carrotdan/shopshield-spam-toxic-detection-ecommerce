"""Docs/04 serving contract: meta refusal, loading info, softmax4, parity, degraded."""

import json
from pathlib import Path

import pytest

from app.config import settings
from app.ml.backend import get_backend
from app.ml.meta import ModelLoadError, check_loading_info, load_meta, parse_meta
from app.ml.postprocess import adapt_softmax4, scores_from_logits, sigmoid
from app.ml.torch_backend import TorchBackend
from app.moderation.normalize import clean_text_v1

TESTS_DIR = Path(__file__).parent
SOFTMAX4_ORDER = ["normal", "toxic", "spam", "toxic_spam"]


def base_meta(**overrides) -> dict:
    payload = {
        "version": "test-model",
        "arch": "xlm-roberta-base",
        "head_type": "multilabel2",
        "label_order": ["toxic", "spam"],
        "max_length": 256,
        "preprocess": "clean_text_v1",
        "temperature": {"toxic": 1.0, "spam": 1.0},
        "data_split_id": "split-a",
    }
    payload.update(overrides)
    return payload


def test_unknown_preprocess_is_refused():
    with pytest.raises(ModelLoadError):
        parse_meta(base_meta(preprocess="clean_text_v0"))


def test_unknown_head_type_is_refused():
    with pytest.raises(ModelLoadError):
        parse_meta(base_meta(head_type="regression"))


def test_label_order_must_match_head():
    with pytest.raises(ModelLoadError):
        parse_meta(base_meta(label_order=["spam", "toxic", "extra"]))


def test_missing_meta_file_is_refused(tmp_path):
    with pytest.raises(ModelLoadError):
        load_meta(tmp_path)


def test_missing_weights_are_refused_but_pooler_is_ignored():
    check_loading_info(["pooler.dense.weight"], [])
    with pytest.raises(ModelLoadError):
        check_loading_info(["classifier.weight", "pooler.dense.bias"], [])
    with pytest.raises(ModelLoadError):
        check_loading_info([], ["classifier.extra"])


def test_softmax4_adaptation_sums_shared_class():
    probabilities = [0.10, 0.20, 0.30, 0.40]
    toxic, spam = adapt_softmax4(probabilities, SOFTMAX4_ORDER)
    assert round(toxic, 6) == 0.60
    assert round(spam, 6) == 0.70


def test_scores_from_logits_softmax4_and_multilabel():
    toxic, spam = scores_from_logits(
        [0.0, 2.0, 1.0, -1.0], "softmax4", SOFTMAX4_ORDER, {"toxic": 1.0}
    )
    assert 0.0 <= toxic <= 1.0 and 0.0 <= spam <= 1.0
    assert toxic > spam

    toxic, spam = scores_from_logits(
        [2.0, -2.0], "multilabel2", ["toxic", "spam"], {"toxic": 1.0, "spam": 1.0}
    )
    assert round(toxic, 6) == round(sigmoid(2.0), 6)
    assert round(spam, 6) == round(sigmoid(-2.0), 6)


def test_missing_model_dir_runs_degraded(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "MODEL_BACKEND", "torch")
    monkeypatch.setattr(settings, "MODEL_DIR", str(tmp_path / "absent"))

    backend = TorchBackend(settings.MODEL_DIR)
    health = backend.health()

    assert health["loaded"] is False
    assert health["reason"]
    assert get_backend() is None


def test_preprocess_parity_file_when_present():
    path = TESTS_DIR / "preprocess_parity.json"
    if not path.is_file():
        pytest.skip("tests/preprocess_parity.json is not provided yet")
    pairs = json.loads(path.read_text(encoding="utf-8"))
    for pair in pairs:
        assert clean_text_v1(pair["raw"]) == pair["expected"]


def test_logit_parity_when_model_and_fixture_are_present():
    model_dir = Path(settings.MODEL_DIR)
    fixture = model_dir / "logit_parity.json"
    if not fixture.is_file():
        pytest.skip("logit_parity.json is not provided yet (M3 needs models/current)")
    pairs = json.loads(fixture.read_text(encoding="utf-8"))
    backend = TorchBackend(model_dir, device="cpu")
    assert backend.health()["loaded"] is True, backend.health()
    raw_logits = backend.predict_logits([pair["text"] for pair in pairs])
    for pair, got_logits in zip(pairs, raw_logits, strict=True):
        assert len(got_logits) == len(pair["logits"])
        for got, expected in zip(got_logits, pair["logits"], strict=True):
            assert abs(got - expected) <= 1e-2
