"""Generate the model-selection figures for Chapter 3 and the result figures for Chapter 4."""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent

MODEL_ORDER = [
    "infoxlm-base",
    "xlm-roberta-base",
    "bert-base-multilingual-cased",
    "distilbert-base-multilingual-cased",
]
MODEL_COLORS = {
    "infoxlm-base": "#C44E52",
    "xlm-roberta-base": "#4C72B0",
    "bert-base-multilingual-cased": "#55A868",
    "distilbert-base-multilingual-cased": "#8172B3",
}

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 9.5,
        "axes.titlesize": 10.5,
        "axes.titleweight": "bold",
        "axes.labelsize": 9.5,
        "xtick.labelsize": 8.5,
        "ytick.labelsize": 8.5,
        "legend.fontsize": 8.2,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "grid.linestyle": "--",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.dpi": 220,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.08,
    }
)


def load_summary() -> list[dict]:
    data = json.loads(
        (ROOT / "dataset-prepare/model_result/comparison/summary.json").read_text()
    )
    return sorted(data, key=lambda row: row["rank"])


def load_eval() -> dict:
    return json.loads((ROOT / "reports/eval_2026-12-18.json").read_text())


def parse_benchmark() -> dict[tuple[int, str], dict[str, float]]:
    text = (ROOT / "reports/benchmark_2026-12-19.md").read_text()
    pattern = re.compile(
        r"^\s*(\d+)\s+(dynamic|one-by-one)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$",
        re.M,
    )
    rows: dict[tuple[int, str], dict[str, float]] = {}
    for match in pattern.finditer(text):
        batch = int(match.group(1))
        mode = match.group(2)
        rows[(batch, mode)] = {
            "texts_per_s": float(match.group(3)),
            "tokens_per_s": float(match.group(4)),
            "p50_ms": float(match.group(5)),
            "p95_ms": float(match.group(6)),
            "p99_ms": float(match.group(7)),
        }
    if len(rows) != 4:
        raise RuntimeError(f"Expected 4 benchmark rows, found {len(rows)}")
    return rows


def parse_loadtest() -> tuple[list[dict[str, float]], float]:
    text = (ROOT / "reports/loadtest_2026-12-19.md").read_text()
    rows: list[dict[str, float]] = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 10 or not cells[0].isdigit():
            continue
        e2e = [float(part.strip()) for part in cells[9].split("/")]
        rows.append(
            {
                "rate": int(cells[0]),
                "sent": int(cells[1]),
                "processed": int(cells[3]),
                "backlog": int(cells[6]),
                "sustained": float(cells[7]),
                "ingest_p95_ms": float(cells[8].split("/")[1].strip()),
                "e2e_p50_ms": e2e[0],
                "e2e_p95_ms": e2e[1],
                "e2e_p99_ms": e2e[2],
            }
        )
    if len(rows) != 3:
        raise RuntimeError(f"Expected 3 load-test rows, found {len(rows)}")
    target = re.search(r"p95\s*<=\s*(\d+)\s*ms", text)
    if target is None:
        raise RuntimeError("Load-test p95 target not found")
    return rows, float(target.group(1))


def model_names(summary: list[dict]) -> dict[str, str]:
    return {row["model_key"]: row["model"] for row in summary}


def save(fig: plt.Figure, name: str) -> None:
    path = OUT / name
    fig.savefig(path)
    plt.close(fig)
    print(f"wrote {path.name}")


def figure_3_15(summary: list[dict]) -> None:
    names = model_names(summary)
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.4))
    panels = [
        (
            axes[0],
            [
                ("test_macro_f1", "Macro F1"),
                ("test_toxic_f1", "Toxic F1"),
                ("test_spam_f1", "Spam F1"),
            ],
            "F1 score (axis starts at 0.85)",
            "(a) Test metrics by model",
        ),
        (
            axes[1],
            [("macro_f1_en", "English"), ("macro_f1_vi", "Vietnamese")],
            "Macro F1 (axis starts at 0.85)",
            "(b) Macro F1 by language",
        ),
    ]
    bar_width = 0.19
    for ax, metrics, ylabel, title in panels:
        x_pos = np.arange(len(metrics))
        for i, key in enumerate(MODEL_ORDER):
            row = next(item for item in summary if item["model_key"] == key)
            values = [row[field] for field, _ in metrics]
            positions = x_pos + (i - 1.5) * 0.20
            ax.bar(
                positions,
                values,
                width=bar_width,
                color=MODEL_COLORS[key],
                edgecolor="white",
                linewidth=0.5,
                label=names[key],
            )
            for position, value in zip(positions, values):
                ax.text(
                    position,
                    value + 0.002,
                    f"{value:.4f}",
                    ha="center",
                    va="bottom",
                    fontsize=6.3,
                    rotation=90,
                    color="#374151",
                )
        ax.set_xticks(x_pos)
        ax.set_xticklabels([label for _, label in metrics])
        ax.set_xlim(-0.55, len(metrics) - 0.45)
        ax.set_ylim(0.85, 1.0)
        ticks = np.arange(0.85, 1.001, 0.01)
        ax.set_yticks(ticks)
        ax.set_yticklabels([f"{tick:.2f}" for tick in ticks])
        ax.tick_params(axis="y", labelsize=6.8)
        ax.set_ylabel(ylabel, fontsize=9.0)
        ax.set_title(title)
        ax.grid(axis="x", visible=False)
        ax.grid(axis="y", alpha=0.2, linewidth=0.5, linestyle="--")
        ax.set_axisbelow(True)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, 0.01),
    )
    fig.tight_layout(rect=(0, 0.09, 1, 1))
    save(fig, "fig3_15_model_comparison.png")


def figure_3_16(summary: list[dict]) -> None:
    names = model_names(summary)
    fig, axes = plt.subplots(1, 3, figsize=(11.8, 3.55))
    handles = []
    selected: dict[str, tuple[float, tuple[float, float], tuple[float, float]]] = {}
    for key in MODEL_ORDER:
        row = next(item for item in summary if item["model_key"] == key)
        history = json.loads(
            (ROOT / f"dataset-prepare/model_result/history_{key}/training_history.json").read_text()
        )
        log_history = history["log_history"]
        train = [(item["step"], item["loss"]) for item in log_history if "loss" in item and "step" in item]
        val_loss = [(item["epoch"], item["eval_loss"]) for item in log_history if "eval_loss" in item]
        val_f1 = [(item["epoch"], item["eval_macro_f1"]) for item in log_history if "eval_macro_f1" in item]
        color = MODEL_COLORS[key]
        line, = axes[0].plot(
            [p[0] for p in train],
            [p[1] for p in train],
            color=color,
            linewidth=1.0,
            alpha=0.78,
            label=names[key],
        )
        handles.append(line)
        axes[1].plot(
            [p[0] for p in val_loss],
            [p[1] for p in val_loss],
            color=color,
            marker="o",
            markersize=4,
            linewidth=1.7,
            label=names[key],
        )
        axes[2].plot(
            [p[0] for p in val_f1],
            [p[1] for p in val_f1],
            color=color,
            marker="o",
            markersize=4,
            linewidth=1.7,
            label=names[key],
        )
        epoch = float(row["best_epoch"])
        best_loss = min(val_loss, key=lambda p: abs(p[0] - epoch))
        best_f1 = min(val_f1, key=lambda p: abs(p[0] - epoch))
        selected[key] = (epoch, best_loss, best_f1)

    for key in MODEL_ORDER:
        _, best_loss, best_f1 = selected[key]
        for ax, point in ((axes[1], best_loss), (axes[2], best_f1)):
            ax.scatter(
                [point[0]],
                [point[1]],
                s=78,
                facecolors="none",
                edgecolors="#111827",
                linewidths=1.0,
                zorder=5,
            )

    axes[0].set_title("(a) Training loss")
    axes[0].set_xlabel("Training step")
    axes[0].set_ylabel("Loss")
    axes[1].set_title("(b) Validation loss")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Validation loss")
    axes[1].set_xticks(range(1, 8))
    axes[1].text(
        0.02,
        0.97,
        "hollow ring = selected epoch",
        transform=axes[1].transAxes,
        fontsize=7.4,
        color="#374151",
        va="top",
    )
    axes[2].set_title("(c) Validation macro F1")
    axes[2].set_xlabel("Epoch")
    axes[2].set_ylabel("Macro F1")
    axes[2].set_xticks(range(1, 8))
    axes[2].set_ylim(0.90, 0.96)
    fig.legend(
        handles,
        [names[key] for key in MODEL_ORDER],
        loc="lower center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, -0.01),
    )
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    save(fig, "fig3_16_training_curves.png")


def figure_4_1(eval_data: dict) -> None:
    model = eval_data["headline"]["model"]
    tasks = [("toxic", "(a) Toxic"), ("spam", "(b) Spam")]
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.9))
    for ax, (label, title) in zip(axes, tasks):
        metrics = model[label]["review"]
        matrix = np.array(
            [
                [metrics["tn"], metrics["fp"]],
                [metrics["fn"], metrics["tp"]],
            ],
            dtype=float,
        )
        known = int(matrix.sum())
        ax.imshow(matrix, cmap="Blues", vmin=0, vmax=matrix.max())
        ax.grid(False)
        ax.set_xticks([0, 1])
        ax.set_yticks([0, 1])
        ax.set_xticklabels(["Negative", "Positive"])
        ax.set_yticklabels(["Negative", "Positive"])
        ax.set_xlabel("Predicted label")
        ax.set_ylabel("True label")
        ax.set_title(f"{title} (known n = {known:,})")
        threshold = matrix.max() * 0.55
        for row in range(2):
            for col in range(2):
                value = int(matrix[row, col])
                ax.text(
                    col,
                    row,
                    f"{value:,}",
                    ha="center",
                    va="center",
                    fontsize=12,
                    fontweight="bold",
                    color="white" if value > threshold else "#1F2937",
                )
        share = matrix.diagonal().sum() / known * 100
        ax.text(
            0.5,
            -0.27,
            f"Correct: {int(matrix.diagonal().sum()):,} / {known:,} ({share:.1f}%)",
            ha="center",
            va="top",
            transform=ax.transAxes,
            fontsize=8.5,
            color="#4B5563",
        )
    fig.tight_layout()
    save(fig, "fig4_1_confusion_matrices.png")


def figure_4_2(eval_data: dict) -> None:
    workload = eval_data["headline"]["workload"]
    counts = workload["counts"]
    total = workload["items"]
    errors_path = ROOT / "reports/errors_2026-12-18.csv"
    errors = list(csv.DictReader(errors_path.open()))
    error_counts: dict[tuple[str, str], int] = {}
    for row in errors:
        key = (row["label"], row["kind"])
        error_counts[key] = error_counts.get(key, 0) + 1

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(10.4, 3.6), gridspec_kw={"width_ratios": [1.0, 1.15]}
    )
    decisions = [("APPROVE", "Approve", "#4E9A68"), ("REVIEW", "Review", "#D98E2B"), ("HIDE", "Hide", "#C0504D")]
    y = np.arange(len(decisions))
    values = [counts[key] for key, _, _ in decisions]
    colors = [color for _, _, color in decisions]
    ax1.barh(y, values, color=colors, height=0.62)
    for pos, value in zip(y, values):
        ax1.text(
            value + max(values) * 0.015,
            pos,
            f"{value:,} ({value / total * 100:.1f}%)",
            va="center",
            ha="left",
            fontsize=9,
        )
    ax1.set_yticks(y)
    ax1.set_yticklabels([label for _, label, _ in decisions])
    ax1.invert_yaxis()
    ax1.set_xlim(0, max(values) * 1.38)
    ax1.set_xlabel(f"Number of decisions (n = {total:,})")
    ax1.set_title("(a) Decision workload")

    labels = ["Toxic", "Spam"]
    fn = [error_counts.get((label.lower(), "false_negative"), 0) for label in labels]
    fp = [error_counts.get((label.lower(), "false_positive"), 0) for label in labels]
    x = np.arange(len(labels))
    width = 0.32
    bars_fn = ax2.bar(
        x - width / 2,
        fn,
        width,
        label="False negative (missed)",
        color="#C44E52",
        edgecolor="white",
        linewidth=0.5,
    )
    bars_fp = ax2.bar(
        x + width / 2,
        fp,
        width,
        label="False positive (false alarm)",
        color="#D98E2B",
        edgecolor="white",
        linewidth=0.5,
    )
    for bars in (bars_fn, bars_fp):
        for bar in bars:
            height = bar.get_height()
            ax2.text(
                bar.get_x() + bar.get_width() / 2,
                height + 0.5,
                f"{int(height)}",
                ha="center",
                va="bottom",
                fontsize=8.8,
            )
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels)
    ax2.set_ylim(0, 42)
    ax2.set_yticks(range(0, 36, 5))
    ax2.set_ylabel(f"Saved error cases (n = {len(errors)})")
    ax2.set_title("(b) Error cases by label and type")
    ax2.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    save(fig, "fig4_2_workload_errors.png")


def figure_4_3(benchmark: dict, loadtest: list[dict], target_ms: float) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.0, 3.7))
    batches = [16, 32]
    x = np.arange(len(batches))
    width = 0.32
    dynamic = [benchmark[(batch, "dynamic")]["texts_per_s"] for batch in batches]
    one_by_one = [benchmark[(batch, "one-by-one")]["texts_per_s"] for batch in batches]
    b1 = ax1.bar(
        x - width / 2,
        dynamic,
        width,
        label="Dynamic padding (batched)",
        color="#4C72B0",
        edgecolor="white",
        linewidth=0.5,
    )
    b2 = ax1.bar(
        x + width / 2,
        one_by_one,
        width,
        label="One-by-one calls",
        color="#9CA3AF",
        edgecolor="white",
        linewidth=0.5,
    )
    for bar, value in zip(b1, dynamic):
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            value + 12,
            f"{value:.1f}",
            ha="center",
            va="bottom",
            fontsize=8.6,
            fontweight="bold",
        )
    for bar, value in zip(b2, one_by_one):
        ax1.text(
            bar.get_x() + bar.get_width() / 2,
            value + 12,
            f"{value:.1f}",
            ha="center",
            va="bottom",
            fontsize=8.4,
        )
    for pos, dyn, base in zip(x, dynamic, one_by_one):
        ax1.text(pos - width / 2, dyn + 88, f"{dyn / base:.1f}×", ha="center", va="bottom", fontsize=8.5, color="#1F4E79")
    ax1.set_xticks(x)
    ax1.set_xticklabels([f"Batch size {batch}" for batch in batches])
    ax1.set_ylim(0, 1000)
    ax1.set_ylabel("Throughput (texts/s)")
    ax1.set_title("(a) Inference throughput")
    ax1.legend(loc="upper left", frameon=False)

    rates = [row["rate"] for row in loadtest]
    latency = [row["e2e_p95_ms"] for row in loadtest]
    bars = ax2.bar(
        np.arange(len(rates)),
        latency,
        width=0.58,
        color="#C0504D",
        edgecolor="white",
        linewidth=0.5,
    )
    top = max(max(latency), target_ms) * 1.25
    for bar, value in zip(bars, latency):
        ax2.text(
            bar.get_x() + bar.get_width() / 2,
            value + top * 0.03,
            f"{value:,.1f}",
            ha="center",
            va="bottom",
            fontsize=8.6,
        )
    ax2.axhline(
        target_ms,
        color="#B91C1C",
        linestyle="--",
        linewidth=1.5,
        label=f"Target p95 ≤ {target_ms:,.0f} ms",
    )
    ax2.set_xticks(np.arange(len(rates)))
    ax2.set_xticklabels([f"{rate} req/s" for rate in rates])
    ax2.set_ylim(0, top)
    ax2.set_ylabel("End-to-end p95 latency (ms)")
    ax2.set_xlabel("Offered rate")
    ax2.set_title("(b) Load-test end-to-end p95 latency")
    ax2.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    save(fig, "fig4_3_benchmark_loadtest.png")


def main() -> None:
    summary = load_summary()
    eval_data = load_eval()
    benchmark = parse_benchmark()
    loadtest, target_ms = parse_loadtest()
    figure_3_15(summary)
    figure_3_16(summary)
    figure_4_1(eval_data)
    figure_4_2(eval_data)
    figure_4_3(benchmark, loadtest, target_ms)


if __name__ == "__main__":
    main()
