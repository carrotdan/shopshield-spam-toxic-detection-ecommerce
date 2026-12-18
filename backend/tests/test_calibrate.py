"""Calibration on synthetic logits (docs/04 §Calibration)."""

import numpy as np
import pytest

from app.ml.calibrate import calibrate


def synthetic_logits(rows: int = 600, positives: int = 200, seed: int = 3) -> dict:
    rng = np.random.default_rng(seed)
    labels = np.zeros((rows, 2), dtype=float)
    logits = np.zeros((rows, 2), dtype=float)
    for column in range(2):
        labels[:positives, column] = 1
        logits[:positives, column] = rng.normal(3.0, 1.0, positives)
        logits[positives:, column] = rng.normal(-1.5, 1.0, rows - positives)
        rng.shuffle(labels[:, column])
    return {
        "logits": logits,
        "y_toxic": labels[:, 0].astype(int),
        "y_spam": labels[:, 1].astype(int),
        "lang": np.array(["vi"] * rows),
        "quality": np.array(["real"] * rows),
        "source": np.array(["test"] * rows),
    }


def test_calibration_picks_temperature_and_sane_thresholds():
    result = calibrate(synthetic_logits())

    for label in ("toxic", "spam"):
        assert result["temperature"][label] > 0
        thresholds = result["thresholds"][label]
        assert 0.30 <= thresholds["review"] < thresholds["hide"] <= 0.999
        assert thresholds["hide"] >= 0.80
        report = result["report"]["labels"][label]
        assert report["positives"] == 200
        assert report["ece_after"] <= report["ece_before"]


def test_calibration_aborts_with_too_few_positives():
    data = synthetic_logits()
    data["y_toxic"] = np.where(data["y_toxic"] == 1, 0, data["y_toxic"])
    data["y_toxic"][:10] = 1

    with pytest.raises(SystemExit):
        calibrate(data)
