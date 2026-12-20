"""Offline evaluation of the full pipeline on a CSV split (docs/09).

Run from `backend/`:
    python scripts/eval_offline.py --split test --policy default --out ../reports/

No DB: L0 + L1 rules with an empty tenant rule set + model + `decide()`. Near-duplicate and
burst layers are excluded because CSV rows have no authors. Writes `eval_<date>.md` and
`eval_<date>.json`, with `errors_<date>_*.csv` for the error analysis.
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from app.config import settings
from app.ml.backend import ModelBackend, Scores, get_backend
from app.ml.meta import ModelLoadError, load_meta
from app.moderation.decide import decide
from app.moderation.normalize import normalize
from app.moderation.policy import default_policy, merge_policy
from app.moderation.rules import contact_evidence
from app.moderation.types import Evidence, Result

LABELS = ("toxic", "spam")
ROBUST_VARIANTS = ("no_accent", "leet", "phone_spaced", "char_insert", "vowel_repeat")
CAVEAT = (
    "Dataset prevalence differs from production; these precision and recall numbers are not "
    "production estimates. Counts are shown next to every rate."
)


# --- data ------------------------------------------------------------------


def load_rows(path: Path) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for index, raw in enumerate(csv.DictReader(handle)):
            text = raw.get("text") or ""
            if not text.strip():
                continue
            rows.append(
                {
                    "index": index,
                    "id": raw.get("id") or str(index),
                    "text": text,
                    "y_toxic": _label(raw.get("y_toxic")),
                    "y_spam": _label(raw.get("y_spam")),
                    "rating": _int(raw.get("rating")),
                    "source": raw.get("source") or "unknown",
                    "lang": raw.get("lang") or "unknown",
                    "quality": raw.get("quality") or "",
                    "variant": raw.get("variant") or "",
                    "neg_legit": _int(raw.get("neg_legit")),
                    "split_id": raw.get("split_id") or "",
                }
            )
    return rows


def _label(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return -1


def _int(value) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def check_leakage(rows: list[dict], meta, allow_mismatch: bool) -> str | None:
    """Refuse to evaluate a model on the split it was trained on (docs/09 §Leakage guard)."""
    row_splits = {row["split_id"] for row in rows if row["split_id"]}
    model_split = getattr(meta, "data_split_id", None)
    if not model_split:
        return "model_meta.json has no data_split_id; leakage cannot be checked"
    if row_splits & {model_split}:
        message = (
            f"split mismatch: the CSV has split_id(s) {sorted(row_splits)} and the model was "
            f"trained on '{model_split}'"
        )
        if not allow_mismatch:
            raise SystemExit(f"refusing to run: {message} (use --allow-mismatch to override)")
        return f"WARNING {message}"
    return None


# --- scoring ---------------------------------------------------------------


def score_rows(
    rows: list[dict], backend: ModelBackend | None, batch: int = 64
) -> list[Result | None]:
    results: list[Result | None] = [None] * len(rows)
    if backend is None:
        return results
    for start in range(0, len(rows), batch):
        chunk = rows[start : start + batch]
        scores = backend.predict([normalize(row["text"]).model_text for row in chunk])
        for offset, _row in enumerate(chunk):
            results[start + offset] = scores[offset]
    return results


def evaluate_row(
    row: dict,
    scores: Scores | None,
    policy: dict,
    *,
    model_only: bool = False,
    rules_only: bool = False,
) -> Result:
    views = normalize(row["text"])
    evidence, signals = contact_evidence(views, [])
    if model_only:
        evidence = Evidence()
        signals = []
    score_dict = None if rules_only or scores is None else scores.as_dict()
    return decide(views, evidence, signals, score_dict, row["rating"], policy)


# --- metrics ---------------------------------------------------------------


def _safe_div(numerator: float, denominator: float) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def binary_metrics(y: list[int], predicted: list[bool]) -> dict:
    tp = sum(1 for truth, flag in zip(y, predicted, strict=True) if truth == 1 and flag)
    fp = sum(1 for truth, flag in zip(y, predicted, strict=True) if truth != 1 and flag)
    fn = sum(1 for truth, flag in zip(y, predicted, strict=True) if truth == 1 and not flag)
    tn = sum(1 for truth, flag in zip(y, predicted, strict=True) if truth != 1 and not flag)
    precision = _safe_div(tp, tp + fp)
    recall = _safe_div(tp, tp + fn)
    f1 = round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def average_precision(y: list[int], scores: list[float]) -> float:
    pairs = sorted(zip(scores, y, strict=True), key=lambda pair: pair[0], reverse=True)
    positives = sum(1 for _, truth in pairs if truth == 1)
    if not positives:
        return 0.0
    hit = 0
    total = 0.0
    for rank, (_, truth) in enumerate(pairs, start=1):
        if truth == 1:
            hit += 1
            total += hit / rank
    return round(total / positives, 4)


def expected_calibration_error(y: list[int], scores: list[float], bins: int = 10) -> float:
    if not scores:
        return 0.0
    buckets: dict[int, list[float]] = defaultdict(lambda: [0, 0.0, 0])
    for truth, score in zip(y, scores, strict=True):
        key = min(bins - 1, int(score * bins))
        buckets[key][0] += 1
        buckets[key][1] += score
        buckets[key][2] += 1 if truth == 1 else 0
    error = 0.0
    for count, total, positives in buckets.values():
        error += count / len(scores) * abs(total / count - positives / count)
    return round(error, 4)


def label_slice(rows: list[dict], label: str) -> tuple[list[int], list[int]]:
    keep = [index for index, row in enumerate(rows) if row[f"y_{label}"] != -1]
    return keep, [rows[index][f"y_{label}"] for index in keep]


def model_metrics(rows, scored, policy, label) -> dict:
    keep, y = label_slice(rows, label)
    if not keep or any(scored[index] is None for index in keep):
        return {}
    probabilities = [scored[index].as_dict()[label] for index in keep]
    thresholds = policy[label]
    output = {
        "known": len(keep),
        "positives": sum(1 for value in y if value == 1),
        "average_precision": average_precision(y, probabilities),
        "ece": expected_calibration_error(y, probabilities),
    }
    for name in ("review", "hide"):
        predicted = [value >= thresholds[name] for value in probabilities]
        output[name] = binary_metrics(y, predicted)
    return output


def system_metrics(rows, results, label) -> dict:
    keep, y = label_slice(rows, label)
    if not keep:
        return {}
    hidden = [results[index].decision == "HIDE" for index in keep]
    reviewed = [results[index].decision in ("HIDE", "REVIEW") for index in keep]
    hide = binary_metrics(y, hidden)
    catch = binary_metrics(y, reviewed)
    normals = [index for index in keep if rows[index][f"y_{label}"] == 0]
    normal_pass = _safe_div(
        sum(1 for index in normals if results[index].decision == "APPROVE"), len(normals)
    )
    return {
        "known": len(keep),
        "auto_hide": hide,
        "catch": catch,
        "normal_pass_through": normal_pass,
    }


def workload(rows, results) -> dict:
    total = len(rows)
    counts = Counter(result.decision for result in results)
    return {
        "items": total,
        "review_rate": _safe_div(counts["REVIEW"] + counts["HIDE"], total),
        "hide_rate": _safe_div(counts["HIDE"], total),
        "approve_rate": _safe_div(counts["APPROVE"], total),
        "counts": dict(counts),
    }


def safety_metrics(rows, results) -> dict:
    gold = [index for index, row in enumerate(rows) if row["neg_legit"] == 1]
    proxy = gold or [
        index
        for index, row in enumerate(rows)
        if row["rating"] is not None
        and row["rating"] <= 2
        and row["y_toxic"] in (0, -1)
        and row["y_spam"] in (0, -1)
    ]
    if not proxy:
        return {"items": 0, "note": "no neg_legit rows and no low-rating proxy rows"}
    hidden = sum(1 for index in proxy if results[index].decision == "HIDE")
    reviewed = sum(1 for index in proxy if results[index].decision == "REVIEW")
    return {
        "items": len(proxy),
        "basis": "neg_legit" if gold else "proxy (rating<=2, labels 0/unknown)",
        "hidden": hidden,
        "reviewed": reviewed,
        "false_hide_rate": _safe_div(hidden, len(proxy)),
        "false_review_rate": _safe_div(reviewed, len(proxy)),
    }


def count_resolved_before_model(results) -> dict:
    counts = Counter(result.layer for result in results)
    total = max(len(results), 1)
    before = sum(
        count
        for layer, count in counts.items()
        if layer in ("l0_empty", "l1_memory", "l1_rules", "l1_5_dedup")
    )
    return {"counts": dict(counts), "share": round(before / total, 4)}


def subset(rows, results, predicate) -> tuple[list[dict], list[Result]]:
    keep = [index for index, row in enumerate(rows) if predicate(row)]
    return [rows[index] for index in keep], [results[index] for index in keep]


def per_group(rows, results, key: str) -> dict:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        groups[row[key] or "unknown"].append(index)
    output = {}
    for name, indexes in sorted(groups.items()):
        group_rows = [rows[index] for index in indexes]
        group_results = [results[index] for index in indexes]
        output[name] = {
            "items": len(indexes),
            "workload": workload(group_rows, group_results),
            "toxic": system_metrics(group_rows, group_results, "toxic"),
            "spam": system_metrics(group_rows, group_results, "spam"),
        }
    return output


def error_rows(rows, results, label, kind: str, limit: int = 30) -> list[dict]:
    rows_out = []
    for index, row in enumerate(rows):
        truth = row[f"y_{label}"]
        if truth == -1:
            continue
        hidden = results[index].decision == "HIDE"
        if kind == "false_positive" and hidden and truth != 1:
            score = (results[index].p_toxic if label == "toxic" else results[index].p_spam) or 0.0
            rows_out.append((score, index))
        if kind == "false_negative" and not hidden and truth == 1:
            score = (results[index].p_toxic if label == "toxic" else results[index].p_spam) or 0.0
            rows_out.append((-score, index))
    rows_out.sort()
    selected = [index for _, index in rows_out[:limit]]
    return [
        {
            "id": rows[index]["id"],
            "label": label,
            "kind": kind,
            "decision": results[index].decision,
            "p_toxic": results[index].p_toxic,
            "p_spam": results[index].p_spam,
            "y_toxic": rows[index]["y_toxic"],
            "y_spam": rows[index]["y_spam"],
            "lang": rows[index]["lang"],
            "source": rows[index]["source"],
            "text": rows[index]["text"],
        }
        for index in selected
    ]


# --- report ----------------------------------------------------------------


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _metric_line(name: str, metrics: dict) -> str:
    if not metrics:
        return f"| {name} | - | - | - | - | - |"
    return (
        f"| {name} | {metrics['tp']} | {metrics['fp']} | {metrics['fn']} | "
        f"{_pct(metrics['precision'])} | {_pct(metrics['recall'])} |"
    )


def render_markdown(summary: dict) -> str:
    lines = [f"# Offline evaluation {summary['date']}", ""]
    if summary["warnings"]:
        lines += [f"> **{warning}**" for warning in summary["warnings"]] + [""]
    lines += [
        f"- backend: `{summary['backend']}` version `{summary['model_version']}`",
        f"- split: `{summary['split']}` rows: {summary['rows']}",
        f"- policy: {summary['policy_mode']}",
        f"- caveat: {CAVEAT}",
        "",
        "## 1. Model-only metrics (Vietnamese, real rows)",
        "",
        "| label | threshold | TP | FP | FN | precision | recall |",
        "|---|---|---|---|---|---|---|",
    ]
    for label in LABELS:
        block = summary["headline"]["model"][label]
        for threshold in ("review", "hide"):
            metrics = block[threshold]
            lines.append(
                f"| {label} | {threshold} | {metrics['tp']} | {metrics['fp']} | {metrics['fn']} | "
                f"{_pct(metrics['precision'])} | {_pct(metrics['recall'])} |"
            )
        ap = block["average_precision"]
        ece = block["ece"]
        lines.append(f"| {label} | PR-AUC | | | | {ap:.3f} | ECE {ece:.3f} |")
    lines += ["", "## 2. System-level decisions (HIDE = positive)", ""]
    for label in LABELS:
        block = summary["headline"]["system"][label]
        lines += [
            f"### {label}",
            "",
            "| set | TP | FP | FN | precision | recall |",
            "|---|---|---|---|---|---|",
            _metric_line("auto-hide", block["auto_hide"]),
            _metric_line("catch (HIDE+REVIEW)", block["catch"]),
            "",
            f"- normal pass-through: {_pct(block['normal_pass_through'])}",
            f"- review rate (all items): {_pct(summary['headline']['workload']['review_rate'])}",
            "",
        ]
    safety = summary["headline"]["safety"]
    lines += ["## 3. Safety on legitimate criticism", ""]
    if not safety.get("items"):
        note = safety.get("note") or "no legitimate-criticism rows"
        lines.append(f"Not measured on this split: {note}.")
    else:
        items = safety["items"]
        basis = safety.get("basis", "unknown")
        hidden = safety.get("hidden", 0)
        reviewed = safety.get("reviewed", 0)
        lines += [
            f"- basis: {basis}",
            f"- items: {items}",
            f"- false-hide rate: {_pct(safety['false_hide_rate'])} "
            f"({hidden}/{items}; target <= 1%)",
            f"- false-review rate: {_pct(safety['false_review_rate'])} ({reviewed}/{items})",
        ]
    lines += [
        "",
        "## 4. By source and robust variant",
        "",
        "| group | items | review rate | toxic auto-hide precision | spam auto-hide precision |",
        "|---|---|---|---|---|",
    ]
    for group, block in summary["headline"]["by_source"].items():
        toxic = block["toxic"].get("auto_hide", {}).get("precision", 0.0)
        spam = block["spam"].get("auto_hide", {}).get("precision", 0.0)
        lines.append(
            f"| source:{group} | {block['items']} | {_pct(block['workload']['review_rate'])} | "
            f"{_pct(toxic)} | {_pct(spam)} |"
        )
    for group, block in summary["headline"]["by_variant"].items():
        if group not in ROBUST_VARIANTS and group != "unknown":
            continue
        toxic = block["toxic"].get("auto_hide", {}).get("precision", 0.0)
        spam = block["spam"].get("auto_hide", {}).get("precision", 0.0)
        lines.append(
            f"| variant:{group} | {block['items']} | {_pct(block['workload']['review_rate'])} | "
            f"{_pct(toxic)} | {_pct(spam)} |"
        )
    layers = summary["headline"]["layers"]
    lines += [
        "",
        "## 5. Layer attribution",
        "",
        f"- share resolved before the model: {_pct(layers['share'])}",
        "",
        "| layer | items |",
        "|---|---|",
    ]
    for layer, count in sorted(layers["counts"].items()):
        lines.append(f"| {layer} | {count} |")
    lines += [
        "",
        "## 6. Ablation (Vietnamese, real rows)",
        "",
        "| setup | spam hide precision | spam catch recall | "
        "toxic hide precision | toxic catch recall |",
        "|---|---|---|---|---|",
    ]
    for setup, block in summary["headline"]["ablation"].items():
        spam = block["spam"]
        toxic = block["toxic"]
        spam_precision = _pct(spam["auto_hide"]["precision"])
        spam_recall = _pct(spam["catch"]["recall"])
        toxic_precision = _pct(toxic["auto_hide"]["precision"])
        toxic_recall = _pct(toxic["catch"]["recall"])
        lines.append(
            f"| {setup} | {spam_precision} | {spam_recall} | {toxic_precision} | {toxic_recall} |"
        )
    lines += [
        "",
        "## 7. Error analysis",
        "",
        f"- false positives and false negatives per label: `errors_{summary['date']}.csv`",
        "",
        "## All-language numbers (for reference)",
        "",
        f"- items: {summary['all_languages']['items']}",
        f"- review rate: {_pct(summary['all_languages']['workload']['review_rate'])}",
        "- spam auto-hide precision: "
        + _pct(summary["all_languages"]["system"]["spam"]["auto_hide"]["precision"]),
        "",
        "> English and synthetic rows inflate these numbers; the headline is Vietnamese-only.",
        "",
    ]
    return "\n".join(lines)


# --- main ------------------------------------------------------------------


def is_headline_row(row: dict) -> bool:
    return row["lang"] == "vi" and row["quality"] not in ("synthetic", "foreign")


def run_eval(
    split_path: Path,
    out_dir: Path,
    backend: ModelBackend | None,
    policy: dict,
    meta=None,
    allow_mismatch: bool = False,
) -> dict:
    rows = load_rows(split_path)
    if not rows:
        raise SystemExit("no rows to evaluate")
    warning = check_leakage(rows, meta, allow_mismatch)
    warnings = [warning] if warning else []

    scores = score_rows(rows, backend)
    results = [evaluate_row(row, scores[index], policy) for index, row in enumerate(rows)]
    model_only = [
        evaluate_row(row, scores[index], policy, model_only=True) for index, row in enumerate(rows)
    ]
    rules_only = [
        evaluate_row(row, scores[index], policy, rules_only=True) for index, row in enumerate(rows)
    ]

    head_rows, head_results = subset(rows, results, is_headline_row)
    head_model_only = [
        result for result, row in zip(model_only, rows, strict=True) if is_headline_row(row)
    ]
    head_rules_only = [
        result for result, row in zip(rules_only, rows, strict=True) if is_headline_row(row)
    ]
    head_scores = [scores[index] for index, row in enumerate(rows) if is_headline_row(row)]

    if not head_rows:
        head_rows, head_results = rows, results
        head_model_only, head_rules_only = model_only, rules_only
        head_scores = scores
        warnings.append("no Vietnamese real rows found; headline uses all rows")

    headline = {
        "items": len(head_rows),
        "model": {label: model_metrics(head_rows, head_scores, policy, label) for label in LABELS},
        "system": {label: system_metrics(head_rows, head_results, label) for label in LABELS},
        "workload": workload(head_rows, head_results),
        "safety": safety_metrics(head_rows, head_results),
        "by_source": per_group(head_rows, head_results, "source"),
        "by_variant": per_group(head_rows, head_results, "variant"),
        "layers": count_resolved_before_model(head_results),
        "ablation": {
            "rules only": {
                label: system_metrics(head_rows, head_rules_only, label) for label in LABELS
            },
            "model only": {
                label: system_metrics(head_rows, head_model_only, label) for label in LABELS
            },
            "rules + model (full)": {
                label: system_metrics(head_rows, head_results, label) for label in LABELS
            },
        },
    }

    date = datetime.now(UTC).strftime("%Y-%m-%d")
    out_dir.mkdir(parents=True, exist_ok=True)
    errors = []
    for label in LABELS:
        for kind in ("false_positive", "false_negative"):
            errors.extend(error_rows(rows, results, label, kind))
    if errors:
        with (out_dir / f"errors_{date}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(errors[0]))
            writer.writeheader()
            writer.writerows(errors)

    summary = {
        "date": date,
        "split": str(split_path),
        "rows": len(rows),
        "backend": backend.name if backend else "none",
        "model_version": getattr(meta, "version", None) or (backend.version if backend else None),
        "policy_mode": policy.get("mode"),
        "warnings": warnings,
        "headline": headline,
        "all_languages": {
            "items": len(rows),
            "workload": workload(rows, results),
            "system": {label: system_metrics(rows, results, label) for label in LABELS},
            "layers": count_resolved_before_model(results),
        },
    }

    (out_dir / f"eval_{date}.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / f"eval_{date}.md").write_text(render_markdown(summary), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="test", help="split name (test, val, robust_test)")
    parser.add_argument("--data-dir", default="../data")
    parser.add_argument("--policy", default="default", help="'default' or a JSON file path")
    parser.add_argument("--out", default="../reports")
    parser.add_argument("--allow-mismatch", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    split_path = Path(args.data_dir) / f"{args.split}.csv"
    if not split_path.is_file():
        print(f"error: {split_path} not found", file=sys.stderr)
        sys.exit(2)

    if args.policy == "default":
        policy = merge_policy(default_policy())
    else:
        policy = merge_policy(json.loads(Path(args.policy).read_text(encoding="utf-8")))

    try:
        meta = load_meta(settings.MODEL_DIR)
    except (ModelLoadError, OSError) as exc:
        print(f"note: no model_meta.json ({exc}); leakage guard cannot read data_split_id")
        meta = None

    backend = get_backend()
    if backend is None:
        print("note: no model backend; model and hybrid numbers will be empty", file=sys.stderr)

    summary = run_eval(
        split_path,
        Path(args.out),
        backend,
        policy,
        meta=meta,
        allow_mismatch=args.allow_mismatch,
    )
    print(json.dumps({key: summary[key] for key in ("rows", "backend", "warnings")}, indent=2))
    report_path = Path(args.out) / f"eval_{summary['date']}.md"
    print(f"wrote {report_path}")


if __name__ == "__main__":
    main()
