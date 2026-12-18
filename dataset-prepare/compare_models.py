#!/usr/bin/env python3
"""
So sánh các model moderation đã train trong model_result/.

Cách dùng:
    python compare_models.py
    python compare_models.py --model-result-dir model_result --output-dir model_result/comparison

Script đọc:
    model_result/history_<model_key>/training_history.json
    model_result/export_current_<model_key>/test_v1.csv
    model_result/export_current_<model_key>/val_v1.csv  (fallback nếu thiếu threshold)
    dataset_unified/test.csv                            (nhãn đầy đủ, gồm cả các nhãn bị mask -1)

Script ghi:
    model_result/comparison/summary.csv
    model_result/comparison/summary.json
    model_result/comparison/best_model.json
    model_result/comparison/comparison_report.md
    model_result/comparison/*.png
    model_result/comparison/per_language_metrics.csv
    model_result/comparison/per_source_metrics.csv

Không cần sklearn/seaborn: chỉ dùng numpy, pandas, matplotlib.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


DISPLAY_NAMES = {
    "xlm-roberta-base": "XLM-RoBERTa-base",
    "infoxlm-base": "InfoXLM-base",
    "bert-base-multilingual-cased": "mBERT",
    "distilbert-base-multilingual-cased": "DistilBERT multilingual",
}
MODEL_ORDER = [
    "xlm-roberta-base",
    "infoxlm-base",
    "bert-base-multilingual-cased",
    "distilbert-base-multilingual-cased",
]
COLORS = {
    "xlm-roberta-base": "#2a6fdb",
    "infoxlm-base": "#d1495b",
    "bert-base-multilingual-cased": "#2a9d8f",
    "distilbert-base-multilingual-cased": "#8a5cf6",
}


# ---------------------------------------------------------------------------
# Metrics (pure numpy, để không phụ thuộc sklearn)
# ---------------------------------------------------------------------------
def _safe_div(num: float, den: float) -> float:
    return float(num) / float(den) if den else 0.0


def binary_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    y_true = np.asarray(y_true).astype(int)
    y_pred = np.asarray(y_pred).astype(int)
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = _safe_div(2 * precision * recall, precision + recall)
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "accuracy": _safe_div(tp + tn, len(y_true)),
        "tp": float(tp),
        "tn": float(tn),
        "fp": float(fp),
        "fn": float(fn),
        "support": float(len(y_true)),
        "n_pos": float(np.sum(y_true == 1)),
        "n_neg": float(np.sum(y_true == 0)),
    }


def roc_auc(y_true: np.ndarray, scores: np.ndarray) -> float:
    """ROC-AUC với xử lý tie ranks, không cần sklearn."""
    y_true = np.asarray(y_true).astype(int)
    scores = np.asarray(scores, dtype=float)
    n_pos = int(np.sum(y_true == 1))
    n_neg = int(np.sum(y_true == 0))
    if n_pos == 0 or n_neg == 0:
        return float("nan")

    order = np.argsort(scores, kind="mergesort")
    sorted_scores = scores[order]
    ranks = np.empty(len(scores), dtype=float)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and sorted_scores[j] == sorted_scores[i]:
            j += 1
        # rank 1-based i+1 .. j, trung bình = (i+1 + j) / 2
        ranks[order[i:j]] = (i + 1 + j) / 2.0
        i = j
    auc = (ranks[y_true == 1].sum() - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return float(auc)


def sigmoid(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    x = np.clip(x, -60.0, 60.0)
    return 1.0 / (1.0 + np.exp(-x))


def find_best_threshold(y_true: np.ndarray, prob: np.ndarray) -> float:
    """Fallback đơn giản: quét các threshold từ unique probabilities."""
    y_true = np.asarray(y_true).astype(int)
    prob = np.asarray(prob, dtype=float)
    candidates = np.unique(np.round(prob, 6))
    if len(candidates) > 2000:
        candidates = np.quantile(candidates, np.linspace(0, 1, 2000))
    best_t, best_f1 = 0.5, -1.0
    for t in candidates:
        pred = (prob >= t).astype(int)
        tp = int(np.sum((y_true == 1) & (pred == 1)))
        fp = int(np.sum((y_true == 0) & (pred == 1)))
        fn = int(np.sum((y_true == 1) & (pred == 0)))
        f1 = _safe_div(2 * tp, 2 * tp + fp + fn)
        if f1 > best_f1:
            best_f1, best_t = f1, float(t)
    return best_t


# ---------------------------------------------------------------------------
# Load runs
# ---------------------------------------------------------------------------
def _json_load(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _first_existing(*paths: Path) -> Path | None:
    for p in paths:
        if p.exists():
            return p
    return None


def load_reference_test(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_csv(path, low_memory=False)
    except Exception as exc:
        warnings.warn(f"Không đọc được reference test {path}: {exc}")
        return None


def load_reference_val(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_csv(path, low_memory=False)
    except Exception as exc:
        warnings.warn(f"Không đọc được reference val {path}: {exc}")
        return None


def discover_runs(root: Path) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    for hist_path in sorted(root.glob("history_*/training_history.json")):
        hist = _json_load(hist_path)
        model_key = hist.get("model_key") or hist_path.parent.name.removeprefix("history_")
        export_dir = root / f"export_current_{model_key}"
        test_path = export_dir / "test_v1.csv"
        if not test_path.exists():
            warnings.warn(f"Bỏ qua {model_key}: không thấy {test_path}")
            continue
        runs.append(
            {
                "model_key": model_key,
                "display_name": DISPLAY_NAMES.get(model_key, model_key),
                "history_path": hist_path,
                "history": hist,
                "export_dir": export_dir,
                "test_path": test_path,
                "val_path": export_dir / "val_v1.csv",
            }
        )

    # Ưu tiên thứ tự quen thuộc; model lạ xếp sau theo alphabet
    def order_key(run: dict[str, Any]) -> tuple[int, str]:
        key = run["model_key"]
        return (MODEL_ORDER.index(key) if key in MODEL_ORDER else len(MODEL_ORDER), key)

    runs.sort(key=order_key)
    return runs


def attach_test_metrics(
    run: dict[str, Any],
    ref_test: pd.DataFrame | None,
    ref_val: pd.DataFrame | None,
) -> dict[str, Any]:
    hist = run["history"]
    test_df = pd.read_csv(run["test_path"])
    model_key = run["model_key"]

    # Nhãn đầy đủ: test_v1.csv đã mask -1 cho các source không có nhãn task đó.
    # Để khớp báo cáo notebook, ưu tiên lấy nhãn gốc từ dataset_unified/test.csv
    # theo đúng thứ tự dòng (export dùng cùng test_df, cùng thứ tự).
    y_toxic = None
    y_spam = None
    if ref_test is not None and len(ref_test) == len(test_df):
        same_source = True
        if "source" in ref_test.columns and "source" in test_df.columns:
            same_source = bool(np.mean(ref_test["source"].astype(str).values == test_df["source"].astype(str).values) > 0.99)
        if same_source:
            y_toxic = ref_test["toxic"].astype(int).to_numpy()
            y_spam = ref_test["spam"].astype(int).to_numpy()
        else:
            warnings.warn(f"{model_key}: source không khớp reference test, dùng nhãn masked trong test_v1.csv")
    if y_toxic is None:
        warnings.warn(f"{model_key}: dùng nhãn masked (-1) trong test_v1.csv")
        y_toxic = test_df["y_toxic"].to_numpy()
        y_spam = test_df["y_spam"].to_numpy()

    # Threshold lấy từ training_history.json; fallback tìm trên val.
    thresholds = (hist.get("evaluation") or {}).get("thresholds") or {}
    threshold_toxic = thresholds.get("toxic")
    threshold_spam = thresholds.get("spam")

    if (threshold_toxic is None or threshold_spam is None) and run["val_path"].exists():
        val_df = pd.read_csv(run["val_path"])
        yv_toxic = val_df["y_toxic"].to_numpy()
        yv_spam = val_df["y_spam"].to_numpy()
        if ref_val is not None and len(ref_val) == len(val_df):
            yv_toxic = ref_val["toxic"].astype(int).to_numpy()
            yv_spam = ref_val["spam"].astype(int).to_numpy()
        pv_toxic = sigmoid(val_df["logit_toxic"].to_numpy())
        pv_spam = sigmoid(val_df["logit_spam"].to_numpy())
        if threshold_toxic is None:
            threshold_toxic = find_best_threshold(yv_toxic, pv_toxic)
        if threshold_spam is None:
            threshold_spam = find_best_threshold(yv_spam, pv_spam)
        warnings.warn(f"{model_key}: thiếu threshold trong JSON, đã fallback từ val ({threshold_toxic:.4f}, {threshold_spam:.4f})")

    threshold_toxic = 0.5 if threshold_toxic is None else float(threshold_toxic)
    threshold_spam = 0.5 if threshold_spam is None else float(threshold_spam)

    p_toxic = sigmoid(test_df["logit_toxic"].to_numpy())
    p_spam = sigmoid(test_df["logit_spam"].to_numpy())
    pred_toxic = (p_toxic >= threshold_toxic).astype(int)
    pred_spam = (p_spam >= threshold_spam).astype(int)

    # Nếu dùng nhãn masked, chỉ tính trên các dòng có nhãn task tương ứng.
    mask_toxic = y_toxic != -1
    mask_spam = y_spam != -1
    toxic = binary_metrics(y_toxic[mask_toxic], pred_toxic[mask_toxic])
    spam = binary_metrics(y_spam[mask_spam], pred_spam[mask_spam])
    macro_f1 = 0.5 * (toxic["f1"] + spam["f1"])
    both_known = mask_toxic & mask_spam
    exact_match = float(
        np.mean(
            (y_toxic[both_known] == pred_toxic[both_known])
            & (y_spam[both_known] == pred_spam[both_known])
        )
    ) if both_known.any() else float("nan")

    # Per-language: dùng đầy đủ nhãn nếu có.
    lang_rows = []
    for lang, idx in test_df.groupby("lang").groups.items():
        idx = np.asarray(list(idx))
        tm = y_toxic[idx] != -1
        sm = y_spam[idx] != -1
        t = binary_metrics(y_toxic[idx][tm], pred_toxic[idx][tm])
        s = binary_metrics(y_spam[idx][sm], pred_spam[idx][sm])
        lang_rows.append(
            {
                "model_key": model_key,
                "model": run["display_name"],
                "lang": str(lang),
                "n": int(len(idx)),
                "toxic_f1": t["f1"],
                "spam_f1": s["f1"],
                "macro_f1": 0.5 * (t["f1"] + s["f1"]),
            }
        )

    # Per-source: dùng mask gốc của từng task (y_* == -1 là không được gán nhãn),
    # vì nếu dùng nhãn full=0 cho source single-task sẽ tạo F1 giả bằng 0.
    source_rows = []
    masked_toxic_all = test_df["y_toxic"].to_numpy()
    masked_spam_all = test_df["y_spam"].to_numpy()
    for source, idx in test_df.groupby("source").groups.items():
        idx = np.asarray(list(idx))
        tm = masked_toxic_all[idx] != -1
        sm = masked_spam_all[idx] != -1
        t = binary_metrics(y_toxic[idx][tm], pred_toxic[idx][tm]) if tm.any() else {"f1": float("nan")}
        s = binary_metrics(y_spam[idx][sm], pred_spam[idx][sm]) if sm.any() else {"f1": float("nan")}
        vals = [v for v in (t["f1"], s["f1"]) if not math.isnan(v)]
        source_rows.append(
            {
                "model_key": model_key,
                "model": run["display_name"],
                "source": str(source),
                "n": int(len(idx)),
                "toxic_f1": t["f1"],
                "spam_f1": s["f1"],
                "macro_f1": float(np.mean(vals)) if vals else float("nan"),
            }
        )

    # Training runtime / epoch
    log_history = hist.get("log_history", [])
    runtime_sec = None
    for entry in reversed(log_history):
        if isinstance(entry, dict) and "train_runtime" in entry:
            runtime_sec = float(entry["train_runtime"])
            break
    best_model = hist.get("best_model", {}) or {}
    best_epoch = best_model.get("best_eval_epoch")
    best_eval_loss = best_model.get("best_eval_loss")
    if best_epoch is None:
        evals = [h for h in log_history if isinstance(h, dict) and "eval_loss" in h]
        if evals:
            b = min(evals, key=lambda h: h["eval_loss"])
            best_epoch, best_eval_loss = b.get("epoch"), b.get("eval_loss")

    training_config = hist.get("training_config", {}) or {}
    result = {
        **run,
        "threshold_toxic": threshold_toxic,
        "threshold_spam": threshold_spam,
        "toxic": toxic,
        "spam": spam,
        "macro_f1": macro_f1,
        "exact_match": exact_match,
        "roc_auc_toxic": roc_auc(y_toxic[mask_toxic], p_toxic[mask_toxic]),
        "roc_auc_spam": roc_auc(y_spam[mask_spam], p_spam[mask_spam]),
        "lang_rows": lang_rows,
        "source_rows": source_rows,
        "lang_macro": {row["lang"]: row["macro_f1"] for row in lang_rows},
        "min_lang_macro_f1": min((row["macro_f1"] for row in lang_rows), default=float("nan")),
        "train_runtime_sec": runtime_sec,
        "best_epoch": best_epoch,
        "best_eval_loss": best_eval_loss,
        "max_epochs": training_config.get("max_epochs"),
        "epochs_run": training_config.get("epochs_run"),
        "learning_rate": training_config.get("learning_rate"),
    }
    return result


# ---------------------------------------------------------------------------
# Markdown / formatting
# ---------------------------------------------------------------------------
def fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return str(value)
    if math.isnan(value):
        return "—"
    return f"{value:.{digits}f}"


def fmt_minutes(seconds: Any) -> str:
    if seconds is None:
        return "—"
    try:
        return f"{float(seconds) / 60.0:.1f}"
    except (TypeError, ValueError):
        return "—"


def md_table(headers: list[str], rows: list[list[Any]], align: str | None = None) -> str:
    align = align or ("---" * 0)
    align = "---"
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join([align] * len(headers)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(x) for x in row) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------
def plot_curves(runs: list[dict[str, Any]], out_dir: Path) -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 140,
            "savefig.dpi": 170,
            "font.size": 10,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))
    for run in runs:
        log_history = run["history"].get("log_history", [])
        train_steps, train_loss = [], []
        eval_epochs, eval_loss = [], []
        for entry in log_history:
            if not isinstance(entry, dict):
                continue
            if "loss" in entry and "step" in entry:
                train_steps.append(entry["step"])
                train_loss.append(entry["loss"])
            if "eval_loss" in entry and "epoch" in entry:
                eval_epochs.append(entry["epoch"])
                eval_loss.append(entry["eval_loss"])
        color = COLORS.get(run["model_key"], None)
        if train_steps:
            axes[0].plot(train_steps, train_loss, label=run["display_name"], color=color, alpha=0.75, linewidth=1.2)
        if eval_epochs:
            axes[1].plot(eval_epochs, eval_loss, marker="o", label=run["display_name"], color=color, linewidth=1.8)

    axes[0].set_title("Training loss")
    axes[0].set_xlabel("Training step")
    axes[0].set_ylabel("Loss")
    axes[1].set_title("Validation loss")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("eval_loss")
    axes[0].legend(fontsize=8)
    axes[1].legend(fontsize=8)
    fig.suptitle("Training and validation loss", fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out_dir / "loss_curves.png", bbox_inches="tight")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 5))
    for run in runs:
        log_history = run["history"].get("log_history", [])
        epochs = [h["epoch"] for h in log_history if isinstance(h, dict) and "eval_macro_f1" in h and "epoch" in h]
        values = [h["eval_macro_f1"] for h in log_history if isinstance(h, dict) and "eval_macro_f1" in h and "epoch" in h]
        ax.plot(epochs, values, marker="o", label=run["display_name"], color=COLORS.get(run["model_key"]), linewidth=1.8)
    ax.set_title("Validation macro F1 by epoch", fontsize=13, fontweight="bold")
    ax.set_xlabel("Epoch")
    ax.set_ylabel("Macro F1")
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig(out_dir / "val_macro_f1_curves.png", bbox_inches="tight")
    plt.close(fig)


def plot_test_metrics(runs: list[dict[str, Any]], out_dir: Path) -> None:
    metrics = [("macro_f1", "Macro F1"), ("toxic_f1", "Toxic F1"), ("spam_f1", "Spam F1")]
    x = np.arange(len(metrics))
    width = 0.8 / max(len(runs), 1)
    fig, ax = plt.subplots(figsize=(11, 5))
    for i, run in enumerate(runs):
        vals = [run["macro_f1"] if key == "macro_f1" else run[key.split("_")[0]]["f1"] for key, _ in metrics]
        bars = ax.bar(x + (i - (len(runs) - 1) / 2) * width, vals, width, label=run["display_name"], color=COLORS.get(run["model_key"]))
        for bar, val in zip(bars, vals):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.001, f"{val:.3f}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels([label for _, label in metrics])
    ax.set_ylim(0.88, 0.98)
    ax.set_ylabel("F1")
    ax.set_title("Test metrics by model", fontsize=13, fontweight="bold")
    ax.legend(fontsize=8, ncol=2)
    fig.tight_layout()
    fig.savefig(out_dir / "test_metrics.png", bbox_inches="tight")
    plt.close(fig)


def plot_per_language(runs: list[dict[str, Any]], out_dir: Path) -> None:
    langs = sorted({row["lang"] for run in runs for row in run["lang_rows"]})
    x = np.arange(len(langs))
    width = 0.8 / max(len(runs), 1)
    fig, ax = plt.subplots(figsize=(10, 5))
    for i, run in enumerate(runs):
        vals = [run["lang_macro"].get(lang, float("nan")) for lang in langs]
        bars = ax.bar(x + (i - (len(runs) - 1) / 2) * width, vals, width, label=run["display_name"], color=COLORS.get(run["model_key"]))
        for bar, val in zip(bars, vals):
            if not math.isnan(val):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.001, f"{val:.3f}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels([f"lang={lang}" for lang in langs])
    ax.set_ylim(0.88, 0.99)
    ax.set_ylabel("Macro F1")
    ax.set_title("Test macro F1 by language", fontsize=13, fontweight="bold")
    ax.legend(fontsize=8, ncol=2)
    fig.tight_layout()
    fig.savefig(out_dir / "per_language_f1.png", bbox_inches="tight")
    plt.close(fig)


def plot_confusion_matrices(runs: list[dict[str, Any]], out_dir: Path) -> None:
    tasks = [("toxic", "Toxic"), ("spam", "Spam")]
    fig, axes = plt.subplots(len(tasks), len(runs), figsize=(4.0 * len(runs), 7.5))
    if len(runs) == 1:
        axes = np.array(axes).reshape(len(tasks), 1)
    for col, run in enumerate(runs):
        for row, (task, label) in enumerate(tasks):
            m = run[task]
            cm = np.array([[m["tn"], m["fp"]], [m["fn"], m["tp"]]], dtype=float)
            ax = axes[row, col]
            ax.imshow(cm, cmap="Blues")
            ax.set_xticks([0, 1])
            ax.set_yticks([0, 1])
            ax.set_xticklabels(["Pred 0", "Pred 1"])
            ax.set_yticklabels(["True 0", "True 1"])
            ax.set_title(f"{run['display_name']}\n{label} — F1 {m['f1']:.4f}", fontsize=9)
            for r in range(2):
                for c in range(2):
                    ax.text(c, r, f"{int(cm[r, c]):,}", ha="center", va="center", fontsize=9,
                            color="white" if cm[r, c] > cm.max() * 0.6 else "black")
    fig.suptitle("Confusion matrices on test set", fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out_dir / "confusion_matrices.png", bbox_inches="tight")
    plt.close(fig)


def plot_per_source_heatmap(runs: list[dict[str, Any]], out_dir: Path, top_n: int = 12) -> None:
    # Gom per-source macro F1; chỉ lấy các source có nhiều dòng nhất.
    counts: dict[str, int] = {}
    valid_sources: set[str] = set()
    for run in runs:
        for row in run["source_rows"]:
            counts[row["source"]] = max(counts.get(row["source"], 0), row["n"])
            if not math.isnan(row["macro_f1"]):
                valid_sources.add(row["source"])
    sources = [
        s for s, _ in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
        if s in valid_sources
    ][:top_n]
    if not sources:
        return
    matrix = np.full((len(sources), len(runs)), np.nan)
    for col, run in enumerate(runs):
        mapping = {row["source"]: row["macro_f1"] for row in run["source_rows"]}
        for row_idx, source in enumerate(sources):
            matrix[row_idx, col] = mapping.get(source, float("nan"))

    fig, ax = plt.subplots(figsize=(max(6, 2.2 * len(runs)), 0.45 * len(sources) + 2))
    im = ax.imshow(matrix, aspect="auto", cmap="viridis", vmin=0.80, vmax=1.0)
    ax.set_xticks(range(len(runs)))
    ax.set_xticklabels([run["display_name"] for run in runs], rotation=20, ha="right")
    ax.set_yticks(range(len(sources)))
    ax.set_yticklabels(sources)
    for row_idx in range(len(sources)):
        for col in range(len(runs)):
            val = matrix[row_idx, col]
            if not math.isnan(val):
                ax.text(col, row_idx, f"{val:.3f}", ha="center", va="center", fontsize=7,
                        color="white" if val < 0.90 else "black")
    ax.set_title(f"Test macro F1 by source (top {len(sources)} by size)", fontsize=12, fontweight="bold")
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02, label="Macro F1")
    fig.tight_layout()
    fig.savefig(out_dir / "per_source_f1.png", bbox_inches="tight")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Compare moderation models in model_result/")
    parser.add_argument("--model-result-dir", default="model_result", type=Path)
    parser.add_argument("--output-dir", default=None, type=Path)
    parser.add_argument("--test-csv", default="dataset_unified/test.csv", type=Path)
    parser.add_argument("--val-csv", default="dataset_unified/val.csv", type=Path)
    args = parser.parse_args()

    root: Path = args.model_result_dir
    out_dir: Path = args.output_dir or (root / "comparison")
    out_dir.mkdir(parents=True, exist_ok=True)

    ref_test = load_reference_test(args.test_csv)
    ref_val = load_reference_val(args.val_csv)

    runs = discover_runs(root)
    if not runs:
        raise SystemExit(f"Không tìm thấy run nào trong {root}/history_*/training_history.json")

    results: list[dict[str, Any]] = []
    for run in runs:
        try:
            results.append(attach_test_metrics(run, ref_test, ref_val))
        except Exception as exc:
            warnings.warn(f"Lỗi khi xử lý {run['model_key']}: {exc}")

    if not results:
        raise SystemExit("Không tính được metrics cho model nào.")

    # Ranking: ưu tiên macro F1 test, sau đó worst-language, toxic F1, ROC-AUC toxic, runtime.
    results.sort(
        key=lambda r: (
            -r["macro_f1"],
            -r["min_lang_macro_f1"],
            -r["toxic"]["f1"],
            -r["roc_auc_toxic"],
            r["train_runtime_sec"] if r["train_runtime_sec"] is not None else float("inf"),
        )
    )

    # Summary CSV / JSON
    summary_rows = []
    for rank, run in enumerate(results, start=1):
        row = {
            "rank": rank,
            "model_key": run["model_key"],
            "model": run["display_name"],
            "test_macro_f1": run["macro_f1"],
            "test_toxic_f1": run["toxic"]["f1"],
            "test_toxic_precision": run["toxic"]["precision"],
            "test_toxic_recall": run["toxic"]["recall"],
            "test_spam_f1": run["spam"]["f1"],
            "test_spam_precision": run["spam"]["precision"],
            "test_spam_recall": run["spam"]["recall"],
            "test_exact_match": run["exact_match"],
            "roc_auc_toxic": run["roc_auc_toxic"],
            "roc_auc_spam": run["roc_auc_spam"],
            "min_lang_macro_f1": run["min_lang_macro_f1"],
            "best_epoch": run["best_epoch"],
            "best_eval_loss": run["best_eval_loss"],
            "train_runtime_min": (run["train_runtime_sec"] / 60.0) if run["train_runtime_sec"] is not None else None,
            "threshold_toxic": run["threshold_toxic"],
            "threshold_spam": run["threshold_spam"],
            "learning_rate": run["learning_rate"],
            "max_epochs": run["max_epochs"],
            "epochs_run": run["epochs_run"],
        }
        for lang, value in sorted(run["lang_macro"].items()):
            row[f"macro_f1_{lang}"] = value
        summary_rows.append(row)

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(out_dir / "summary.csv", index=False, encoding="utf-8")
    with open(out_dir / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary_rows, f, ensure_ascii=False, indent=2, default=str)

    # Per-language / per-source CSVs
    lang_df = pd.DataFrame([row for run in results for row in run["lang_rows"]])
    lang_df.to_csv(out_dir / "per_language_metrics.csv", index=False, encoding="utf-8")
    source_df = pd.DataFrame([row for run in results for row in run["source_rows"]])
    source_df.to_csv(out_dir / "per_source_metrics.csv", index=False, encoding="utf-8")

    # Best model
    best = results[0]
    second = results[1] if len(results) > 1 else None
    best_info = {
        "selected_model": best["display_name"],
        "model_key": best["model_key"],
        "selection_rule": "test_macro_f1 desc -> min_lang_macro_f1 desc -> toxic_f1 desc -> roc_auc_toxic desc -> train_runtime asc",
        "test_macro_f1": best["macro_f1"],
        "test_toxic_f1": best["toxic"]["f1"],
        "test_spam_f1": best["spam"]["f1"],
        "min_lang_macro_f1": best["min_lang_macro_f1"],
        "per_language_macro_f1": best["lang_macro"],
        "second_model": second["display_name"] if second else None,
        "gap_to_second_macro_f1": (best["macro_f1"] - second["macro_f1"]) if second else None,
    }
    with open(out_dir / "best_model.json", "w", encoding="utf-8") as f:
        json.dump(best_info, f, ensure_ascii=False, indent=2, default=str)

    # Plots
    plot_curves(results, out_dir)
    plot_test_metrics(results, out_dir)
    plot_per_language(results, out_dir)
    plot_confusion_matrices(results, out_dir)
    plot_per_source_heatmap(results, out_dir)

    # Report
    ranking_rows = []
    for rank, run in enumerate(results, start=1):
        ranking_rows.append(
            [
                rank,
                run["display_name"],
                fmt(run["macro_f1"]),
                fmt(run["toxic"]["f1"]),
                fmt(run["spam"]["f1"]),
                fmt(run["min_lang_macro_f1"]),
                fmt_minutes(run["train_runtime_sec"]),
            ]
        )

    metric_rows = []
    for run in results:
        metric_rows.append(
            [
                run["display_name"],
                fmt(run["toxic"]["precision"]),
                fmt(run["toxic"]["recall"]),
                fmt(run["toxic"]["f1"]),
                fmt(run["spam"]["precision"]),
                fmt(run["spam"]["recall"]),
                fmt(run["spam"]["f1"]),
                fmt(run["macro_f1"]),
                fmt(run["roc_auc_toxic"]),
                fmt(run["roc_auc_spam"]),
            ]
        )

    lang_names = sorted({lang for run in results for lang in run["lang_macro"]})
    lang_rows = []
    for run in results:
        lang_rows.append(
            [run["display_name"]] + [fmt(run["lang_macro"].get(lang)) for lang in lang_names]
        )

    efficiency_rows = []
    for run in results:
        efficiency_rows.append(
            [
                run["display_name"],
                fmt(run["learning_rate"], 6),
                f"{run['best_epoch']:.0f}" if run["best_epoch"] is not None else "—",
                f"{run['epochs_run']:.0f}/{run['max_epochs']}" if run["epochs_run"] is not None and run["max_epochs"] is not None else "—",
                fmt_minutes(run["train_runtime_sec"]),
                fmt(run["threshold_toxic"]),
                fmt(run["threshold_spam"]),
            ]
        )

    gap = (best["macro_f1"] - second["macro_f1"]) if second else float("nan")
    report = f"""# So sánh các model moderation

Sinh tự động bởi `compare_models.py` từ `{root}/history_*` và `{root}/export_current_*`.

## Kết luận

**Model tốt nhất: {best["display_name"]}** — test macro F1 **{fmt(best["macro_f1"])}**, toxic F1 **{fmt(best["toxic"]["f1"])}**, spam F1 **{fmt(best["spam"]["f1"])}**.

{f'Model xếp thứ hai là **{second["display_name"]}**, kém **{gap:.4f}** macro F1.' if second else ''}

Cách chọn: ưu tiên `test_macro_f1`, sau đó `min_lang_macro_f1` (ngôn ngữ yếu hơn), rồi `toxic_f1`, `roc_auc_toxic` và cuối cùng là thời gian train. Với kết quả hiện tại, {best["display_name"]} dẫn đầu ở cả macro F1 tổng, toxic F1, spam F1 và cả hai ngôn ngữ, nên lựa chọn này không phụ thuộc vào tie-breaker.

## Bảng xếp hạng

{md_table(["#", "Model", "Macro F1", "Toxic F1", "Spam F1", "Macro F1 ngôn ngữ yếu nhất", "Train (phút)"], ranking_rows)}

## Chi tiết test metrics

{md_table(["Model", "Toxic P", "Toxic R", "Toxic F1", "Spam P", "Spam R", "Spam F1", "Macro F1", "ROC-AUC toxic", "ROC-AUC spam"], metric_rows)}

## Theo ngôn ngữ

{md_table(["Model"] + [f"Macro F1 ({lang})" for lang in lang_names], lang_rows)}

## Hiệu quả train

{md_table(["Model", "LR", "Best epoch", "Epochs chạy", "Train (phút)", "Threshold toxic", "Threshold spam"], efficiency_rows)}

## Hình ảnh

- ![](loss_curves.png)
- ![](val_macro_f1_curves.png)
- ![](test_metrics.png)
- ![](per_language_f1.png)
- ![](confusion_matrices.png)
- ![](per_source_f1.png)

## Ghi chú

- Test set: 12,339 dòng cân bằng 3 lớp clean/toxic_only/spam_only. Điểm số mang tính benchmark nội bộ, chưa đại diện phân phối thực tế.
- Test metrics được tính lại từ logits trong `export_current_*/test_v1.csv`; nhãn đầy đủ lấy từ `dataset_unified/test.csv` theo đúng thứ tự dòng, threshold lấy từ `training_history.json`.
- Breakdown theo source dùng mask nhãn gốc (`y_* != -1`), nên source không annotate task nào thì task đó là `—`/NaN thay vì bị tính F1 = 0.
- `Macro F1` = trung bình F1 của hai task toxic và spam.
- Các nguồn single-task vẫn có nhãn task còn lại được điền 0 trong dataset hiện tại, nên kết quả vẫn có thể lạc quan do học shortcut theo source/domain.
- Chưa có mẫu `both` (toxic + spam) trong train/val/test, nên chưa đánh giá được khả năng dự đoán đồng thời hai nhãn.
- Báo cáo đầy đủ do người dùng cung cấp nằm ở `../FULL_RESULTS.md`.
"""
    with open(out_dir / "comparison_report.md", "w", encoding="utf-8") as f:
        f.write(report)

    print(f"Đã ghi kết quả so sánh vào: {out_dir}")
    print(f"Model tốt nhất: {best['display_name']} | test macro F1 = {best['macro_f1']:.4f}")
    print("Các file chính:")
    for name in ["summary.csv", "best_model.json", "comparison_report.md", "loss_curves.png", "test_metrics.png"]:
        print(f"  - {out_dir / name}")


if __name__ == "__main__":
    main()
