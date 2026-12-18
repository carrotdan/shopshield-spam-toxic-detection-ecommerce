"""Calibration and threshold choice on validation logits (docs/04 §Calibration).

CLI:
    python -m app.ml.calibrate --val val_logits.npz --out models/current/model_meta.json

Thresholds are chosen on validation only. The report goes next to `--out` as
`calibration_report.json`.
"""

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.ml.postprocess import sigmoid

DEFAULT_TARGET_HIDE_PRECISION = 0.98
DEFAULT_TARGET_REVIEW_RECALL = 0.90
MIN_KNOWN_POSITIVES = 100
MIN_HIDE_PREDICTIONS = 30
LABELS = ("toxic", "spam")


@dataclass
class ThresholdChoice:
    hide: float
    review: float
    note: str = ""


def _bce(probabilities: np.ndarray, labels: np.ndarray) -> float:
    clipped = np.clip(probabilities, 1e-6, 1 - 1e-6)
    return float(-np.mean(labels * np.log(clipped) + (1 - labels) * np.log(1 - clipped)))


def fit_temperature(logits: np.ndarray, labels: np.ndarray) -> float:
    """Golden-section search over `log T` minimising masked BCE."""
    low, high = math.log(0.05), math.log(20.0)
    inv_phi = (math.sqrt(5.0) - 1.0) / 2.0

    def loss(log_t: float) -> float:
        temperature = math.exp(log_t)
        return _bce(np.array([sigmoid(float(value) / temperature) for value in logits]), labels)

    left = high - inv_phi * (high - low)
    right = low + inv_phi * (high - low)
    loss_left, loss_right = loss(left), loss(right)
    for _ in range(60):
        if loss_left < loss_right:
            high, right, loss_right = right, left, loss_left
            left = high - inv_phi * (high - low)
            loss_left = loss(left)
        else:
            low, left, loss_left = left, right, loss_right
            right = low + inv_phi * (high - low)
            loss_right = loss(right)
    return float(round(math.exp((low + high) / 2.0), 4))


def expected_calibration_error(
    probabilities: np.ndarray, labels: np.ndarray, bins: int = 10
) -> float:
    if probabilities.size == 0:
        return 0.0
    edges = np.linspace(0.0, 1.0, bins + 1)
    error = 0.0
    for index in range(bins):
        mask = (probabilities > edges[index]) & (probabilities <= edges[index + 1])
        if not mask.any():
            continue
        confidence = float(probabilities[mask].mean())
        accuracy = float(labels[mask].mean())
        error += float(mask.mean()) * abs(confidence - accuracy)
    return round(error, 4)


def choose_thresholds(
    probabilities: np.ndarray,
    labels: np.ndarray,
    target_hide_precision: float = DEFAULT_TARGET_HIDE_PRECISION,
    target_review_recall: float = DEFAULT_TARGET_REVIEW_RECALL,
) -> ThresholdChoice:
    note = ""
    hide = None
    for step in range(80, 100):
        threshold = step / 100.0
        predicted = probabilities >= threshold
        if predicted.sum() < MIN_HIDE_PREDICTIONS:
            continue
        precision = float(labels[predicted].mean())
        if precision >= target_hide_precision:
            hide = threshold
            break
    if hide is None:
        hide = 0.99
        note = "hide precision target not reachable with enough positives; using 0.99"

    review = 0.30
    for step in range(99, 29, -1):
        threshold = step / 100.0
        predicted = probabilities >= threshold
        if predicted.sum() == 0:
            continue
        recall = float(labels[predicted].sum() / max(labels.sum(), 1))
        if recall >= target_review_recall:
            review = min(threshold, round(hide - 0.05, 2))
            break
    review = max(0.30, min(review, round(hide - 0.05, 2)))
    return ThresholdChoice(hide=round(hide, 2), review=round(review, 2), note=note)


def _select_rows(data, lang: str, exclude_quality: set[str]) -> np.ndarray:
    mask = np.ones(len(data["logits"]), dtype=bool)
    if "lang" in data and lang != "all":
        mask &= data["lang"] == lang
    if "quality" in data and exclude_quality:
        mask &= ~np.isin(data["quality"], list(exclude_quality))
    return mask


def calibrate(
    data,
    lang: str = "vi",
    exclude_quality: set[str] | None = None,
    target_hide_precision: float = DEFAULT_TARGET_HIDE_PRECISION,
    target_review_recall: float = DEFAULT_TARGET_REVIEW_RECALL,
) -> dict:
    """Return `{"temperature": {...}, "thresholds": {...}, "report": {...}}`."""
    exclude_quality = exclude_quality or {"synthetic", "foreign"}
    mask = _select_rows(data, lang, exclude_quality)
    logits = np.asarray(data["logits"], dtype=float)[mask]
    label_order = [str(label) for label in data["label_order"]] if "label_order" in data else None
    columns = {"toxic": 0, "spam": 1}
    if label_order:
        columns = {label: label_order.index(label) for label in LABELS}

    temperature: dict[str, float] = {}
    thresholds: dict[str, dict[str, float]] = {}
    report: dict = {
        "rows_total": int(len(data["logits"])),
        "rows_used": int(mask.sum()),
        "lang": lang,
        "exclude_quality": sorted(exclude_quality),
        "labels": {},
        "notes": [],
    }

    for label in LABELS:
        y = np.asarray(data[f"y_{label}"], dtype=float)[mask]
        known = y != -1
        positives = int((y[known] == 1).sum())
        if positives < MIN_KNOWN_POSITIVES:
            raise SystemExit(
                f"abort: only {positives} known positives for '{label}' after filtering "
                f"(need {MIN_KNOWN_POSITIVES})"
            )
        head_logits = logits[known, columns[label]]
        head_labels = y[known]
        before = np.array([sigmoid(float(value)) for value in head_logits])
        t = fit_temperature(head_logits, head_labels)
        after = np.array([sigmoid(float(value) / t) for value in head_logits])
        choice = choose_thresholds(after, head_labels, target_hide_precision, target_review_recall)
        temperature[label] = t
        thresholds[label] = {"review": choice.review, "hide": choice.hide}
        if choice.note:
            report["notes"].append(f"{label}: {choice.note}")
        report["labels"][label] = {
            "known": int(known.sum()),
            "positives": positives,
            "temperature": t,
            "ece_before": expected_calibration_error(before, head_labels),
            "ece_after": expected_calibration_error(after, head_labels),
            "thresholds": thresholds[label],
            "bce_before": round(_bce(before, head_labels), 4),
            "bce_after": round(_bce(after, head_labels), 4),
        }

    return {"temperature": temperature, "thresholds": thresholds, "report": report}


def write_meta(path: str | Path, result: dict) -> Path:
    meta_path = Path(path)
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    payload["temperature"] = result["temperature"]
    payload["thresholds"] = result["thresholds"]
    payload["uncalibrated"] = False
    meta_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    report_path = meta_path.parent / "calibration_report.json"
    report_path.write_text(json.dumps(result["report"], indent=2) + "\n", encoding="utf-8")
    return report_path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate a model and pick thresholds")
    parser.add_argument("--val", required=True, help="validation logits .npz")
    parser.add_argument("--out", required=True, help="model_meta.json to update")
    parser.add_argument("--lang", default="vi", help="language filter; 'all' disables it")
    parser.add_argument(
        "--exclude-quality", default="synthetic,foreign", help="comma separated quality values"
    )
    parser.add_argument(
        "--target-hide-precision", type=float, default=DEFAULT_TARGET_HIDE_PRECISION
    )
    parser.add_argument("--target-review-recall", type=float, default=DEFAULT_TARGET_REVIEW_RECALL)
    args = parser.parse_args(argv)

    data = np.load(args.val, allow_pickle=True)
    exclude = {item for item in args.exclude_quality.split(",") if item}
    result = calibrate(
        data,
        lang=args.lang,
        exclude_quality=exclude,
        target_hide_precision=args.target_hide_precision,
        target_review_recall=args.target_review_recall,
    )
    report_path = write_meta(args.out, result)
    for label in LABELS:
        info = result["report"]["labels"][label]
        print(
            f"{label}: T={info['temperature']} hide={info['thresholds']['hide']} "
            f"review={info['thresholds']['review']} "
            f"ECE {info['ece_before']} -> {info['ece_after']} "
            f"(known={info['known']}, positives={info['positives']})"
        )
    print(f"wrote {report_path}")


if __name__ == "__main__":
    main(sys.argv[1:])
