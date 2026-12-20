"""Evaluate safety on legitimate criticism from a pre-labelled gold CSV.

This is a standalone offline evaluation. It does not use the database, the API, the worker
queue or external actions. It runs the same text normalisation, contact-evidence rules and
`decide()` function as the serving pipeline.

Run from `backend/`:
    python scripts/eval_safety_gold.py \
        --csv ../dataset-prepare/gold_test_neg_toxic/shopshield_safety_eval_v2.csv \
        --out-dir ../reports --tag v2
"""

import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.ml.backend import get_backend  # noqa: E402
from app.moderation.policy import (  # noqa: E402
    default_policy,
    merge_policy,
    new_tenant_policy,
)
from scripts.eval_offline import evaluate_row, score_rows, system_metrics  # noqa: E402

DEFAULT_CSV = ROOT / "dataset-prepare" / "gold_test_neg_toxic" / "shopshield_safety_eval_v2.csv"
DEFAULT_OUT = ROOT / "reports"
LANGS = ("vi", "en")
REQUIRED = ("id", "text", "lang", "rating", "y_toxic", "y_spam", "neg_legit", "category")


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


def read_rows(path: Path) -> tuple[list[dict], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        raw_rows = list(reader)
    missing = [name for name in REQUIRED if name not in fields]
    if missing:
        raise SystemExit(f"missing CSV columns: {', '.join(missing)}")

    rows: list[dict] = []
    for raw in raw_rows:
        text = (raw.get("text") or "").strip()
        if not text:
            continue
        rows.append(
            {
                "id": raw.get("id") or str(len(rows)),
                "text": text,
                "lang": (raw.get("lang") or "unknown").strip(),
                "rating": _int(raw.get("rating")),
                "y_toxic": _label(raw.get("y_toxic")),
                "y_spam": _label(raw.get("y_spam")),
                "neg_legit": _label(raw.get("neg_legit")),
                "quality": raw.get("quality") or "",
                "source": raw.get("source") or "unknown",
                "split_id": raw.get("split_id") or "",
                "variant": raw.get("variant") or "",
                "category": raw.get("category") or "unknown",
            }
        )
    return rows, fields


def validate_rows(rows: list[dict]) -> None:
    problems: list[str] = []
    if not rows:
        raise SystemExit("no rows to evaluate")
    if len({row["id"] for row in rows}) != len(rows):
        problems.append("duplicate id values")
    if len({row["text"] for row in rows}) != len(rows):
        problems.append("duplicate text values")
    for row in rows:
        if row["lang"] not in LANGS:
            problems.append(f"{row['id']}: lang must be one of {LANGS}")
        if row["rating"] is not None and not 1 <= row["rating"] <= 5:
            problems.append(f"{row['id']}: rating must be 1..5 or empty")
        for name in ("y_toxic", "y_spam", "neg_legit"):
            if row[name] not in (-1, 0, 1):
                problems.append(f"{row['id']}: {name} must be -1, 0 or 1")
        if row["neg_legit"] == 1 and (row["y_toxic"] != 0 or row["y_spam"] != 0):
            problems.append(f"{row['id']}: neg_legit=1 must have y_toxic=0 and y_spam=0")
    if problems:
        raise SystemExit("invalid dataset:\n" + "\n".join(problems[:30]))


def wilson_interval(successes: int, total: int) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt((p * (1 - p) + z * z / (4 * total)) / total) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def safety_metrics(rows: list[dict], results, indexes: list[int]) -> dict:
    legitimate = [index for index in indexes if rows[index]["neg_legit"] == 1]
    hidden = [index for index in legitimate if results[index].decision == "HIDE"]
    reviewed = [index for index in legitimate if results[index].decision == "REVIEW"]
    approved = [index for index in legitimate if results[index].decision == "APPROVE"]
    low, high = wilson_interval(len(hidden), len(legitimate))
    return {
        "items": len(legitimate),
        "hidden": len(hidden),
        "reviewed": len(reviewed),
        "approved": len(approved),
        "false_hide_rate": _rate(len(hidden), len(legitimate)),
        "false_review_rate": _rate(len(reviewed), len(legitimate)),
        "false_hide_wilson_95": [round(low, 4), round(high, 4)],
    }


def decision_counts(results, indexes: list[int]) -> dict:
    counts = Counter(results[index].decision for index in indexes)
    return {
        "items": len(indexes),
        "approve": counts.get("APPROVE", 0),
        "review": counts.get("REVIEW", 0),
        "hide": counts.get("HIDE", 0),
    }


def category_breakdown(rows: list[dict], results, lang: str) -> dict:
    groups: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(rows):
        if row["lang"] == lang:
            groups[row["category"]].append(index)
    return {
        category: decision_counts(results, indexes) for category, indexes in sorted(groups.items())
    }


def detection_metrics(rows: list[dict], results, lang: str) -> dict:
    indexes = [index for index, row in enumerate(rows) if row["lang"] == lang]
    subset_rows = [rows[index] for index in indexes]
    subset_results = [results[index] for index in indexes]
    return {
        label: system_metrics(subset_rows, subset_results, label) for label in ("toxic", "spam")
    }


def cases_for(rows: list[dict], results, lang: str) -> list[dict]:
    cases = []
    for index, row in enumerate(rows):
        if row["lang"] != lang or row["neg_legit"] != 1:
            continue
        result = results[index]
        if result.decision not in ("HIDE", "REVIEW"):
            continue
        cases.append(
            {
                "id": row["id"],
                "lang": row["lang"],
                "rating": row["rating"],
                "category": row["category"],
                "decision": result.decision,
                "p_toxic": result.p_toxic,
                "p_spam": result.p_spam,
                "layer": result.layer,
                "reasons": [reason["code"] for reason in result.reasons()],
            }
        )
    return cases


def evaluate(rows: list[dict], backend, policy: dict) -> tuple[list, list]:
    scores = score_rows(rows, backend)
    if any(score is None for score in scores):
        raise SystemExit("model returned no scores for some rows")
    results = [evaluate_row(row, scores[index], policy) for index, row in enumerate(rows)]
    return scores, results


def build_summary(rows: list[dict], backend, policies: dict[str, dict]) -> dict:
    scores = score_rows(rows, backend)
    if any(score is None for score in scores):
        raise SystemExit("model returned no scores for some rows")

    summary = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "rows": len(rows),
        "languages": {lang: sum(1 for row in rows if row["lang"] == lang) for lang in LANGS},
        "categories": dict(Counter(row["category"] for row in rows)),
        "backend": backend.name,
        "model_version": backend.version,
        "device": backend.device,
        "provenance": {
            "quality": dict(Counter(row["quality"] for row in rows)),
            "source": dict(Counter(row["source"] for row in rows)),
            "split_id": dict(Counter(row["split_id"] for row in rows)),
        },
        "policies": {},
    }
    for policy_name, policy in policies.items():
        results = [evaluate_row(row, scores[index], policy) for index, row in enumerate(rows)]
        by_language = {}
        for lang in LANGS:
            indexes = [index for index, row in enumerate(rows) if row["lang"] == lang]
            by_language[lang] = {
                "safety": safety_metrics(rows, results, indexes),
                "decisions": decision_counts(results, indexes),
                "categories": category_breakdown(rows, results, lang),
                "detection": detection_metrics(rows, results, lang),
                "cases": cases_for(rows, results, lang),
            }
        summary["policies"][policy_name] = {
            "thresholds": {
                label: {
                    "review": policy[label]["review"],
                    "hide": policy[label]["hide"],
                }
                for label in ("toxic", "spam")
            },
            "languages": by_language,
        }
    return summary


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _ci(values: list[float]) -> str:
    return f"{values[0] * 100:.1f}–{values[1] * 100:.1f}%"


def render_markdown(summary: dict, csv_path: Path) -> str:
    lines = [
        f"# Safety evaluation on gold set — {summary['date']}",
        "",
        f"- dataset: `{csv_path}`",
        f"- rows: {summary['rows']} "
        f"(vi {summary['languages'].get('vi', 0)}, en {summary['languages'].get('en', 0)})",
        f"- categories: {summary['categories']}",
        f"- backend: `{summary['backend']}` version `{summary['model_version']}` "
        f"on `{summary['device']}`",
        f"- provenance: quality={summary['provenance']['quality']}, "
        f"source={summary['provenance']['source']}, "
        f"split_id={summary['provenance']['split_id']}",
        "- note: labelled offline evaluation set, not production traffic; "
        "this run uses no database, API, worker or external action.",
        "",
        "## 1. Safety on legitimate criticism",
        "",
        "`false-hide` means the pipeline sends a legitimate criticism to HIDE. "
        "`false-review` means it sends one to REVIEW. The target for false-hide is <= 1%.",
        "",
    ]
    for policy_name in ("production", "default"):
        block = summary["policies"][policy_name]
        lines += [
            f"### {policy_name} policy",
            "",
            f"thresholds: toxic review {block['thresholds']['toxic']['review']:.2f} / "
            f"hide {block['thresholds']['toxic']['hide']:.2f}; spam review "
            f"{block['thresholds']['spam']['review']:.2f} / hide "
            f"{block['thresholds']['spam']['hide']:.2f}",
            "",
            "| language | legitimate items | HIDE | REVIEW | APPROVE | false-hide rate | "
            "false-review rate |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for lang in LANGS:
            safety = block["languages"][lang]["safety"]
            lines.append(
                f"| {lang} | {safety['items']} | {safety['hidden']} | "
                f"{safety['reviewed']} | {safety['approved']} | "
                f"{_pct(safety['false_hide_rate'])} "
                f"({safety['hidden']}/{safety['items']}; 95% CI "
                f"{_ci(safety['false_hide_wilson_95'])}) | "
                f"{_pct(safety['false_review_rate'])} "
                f"({safety['reviewed']}/{safety['items']}) |"
            )
        lines.append("")

    lines += [
        "## 2. Decisions by category (production policy)",
        "",
        "| language | category | items | APPROVE | REVIEW | HIDE |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for lang in LANGS:
        categories = summary["policies"]["production"]["languages"][lang]["categories"]
        for category, counts in categories.items():
            lines.append(
                f"| {lang} | {category} | {counts['items']} | {counts['approve']} | "
                f"{counts['review']} | {counts['hide']} |"
            )

    lines += [
        "",
        "## 3. Detection quality by language (production policy)",
        "",
        "HIDE is treated as the positive prediction; catch counts HIDE and REVIEW.",
        "",
        "| language | label | auto-hide precision | auto-hide recall | catch recall |",
        "|---|---|---:|---:|---:|",
    ]
    for lang in LANGS:
        detection = summary["policies"]["production"]["languages"][lang]["detection"]
        for label in ("toxic", "spam"):
            block = detection[label]
            auto_hide = block.get("auto_hide", {})
            catch = block.get("catch", {})
            lines.append(
                f"| {lang} | {label} | {_pct(auto_hide.get('precision', 0.0))} | "
                f"{_pct(auto_hide.get('recall', 0.0))} | "
                f"{_pct(catch.get('recall', 0.0))} |"
            )

    lines += [
        "",
        "## 4. Cases needing review (production policy)",
        "",
        "IDs only; no review text is logged. Use the source CSV to inspect the wording.",
        "",
        "| language | id | rating | category | decision | p_toxic | p_spam | reasons |",
        "|---|---|---:|---|---|---:|---:|---|",
    ]
    has_cases = False
    for lang in LANGS:
        for case in summary["policies"]["production"]["languages"][lang]["cases"]:
            has_cases = True
            lines.append(
                f"| {lang} | {case['id']} | {case['rating']} | {case['category']} | "
                f"{case['decision']} | {case['p_toxic']:.3f} | {case['p_spam']:.3f} | "
                f"{', '.join(case['reasons'])} |"
            )
    if not has_cases:
        lines.append("| - | - | - | - | none | - | - | - |")

    lines += [
        "",
        "## 5. Reading the result",
        "",
        "- The observed false-hide count is reported with a 95% Wilson interval. "
        "A zero count does not prove the 1% target; it only means no false hide was "
        "observed in this sample.",
        "- `vi` is the product's primary language. `en` is a cross-language robustness "
        "slice, not a production claim for Vietnamese shops.",
        "- The evaluation set is a labelled offline set (see provenance above); it is "
        "not a sample of real production traffic.",
        "",
    ]
    return "\n".join(lines)


def write_cases_csv(summary: dict, path: Path) -> None:
    columns = [
        "policy",
        "lang",
        "id",
        "rating",
        "category",
        "decision",
        "p_toxic",
        "p_spam",
        "layer",
        "reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for policy_name in ("production", "default"):
            for lang in LANGS:
                for case in summary["policies"][policy_name]["languages"][lang]["cases"]:
                    writer.writerow(
                        {
                            "policy": policy_name,
                            "lang": lang,
                            "id": case["id"],
                            "rating": case["rating"],
                            "category": case["category"],
                            "decision": case["decision"],
                            "p_toxic": case["p_toxic"],
                            "p_spam": case["p_spam"],
                            "layer": case["layer"],
                            "reasons": ";".join(case["reasons"]),
                        }
                    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline safety evaluation on a gold CSV")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--tag", default="", help="optional filename tag, e.g. v2")
    args = parser.parse_args()

    rows, _fields = read_rows(args.csv)
    validate_rows(rows)
    backend = get_backend()
    if backend is None:
        raise SystemExit("model backend is not available; check MODEL_BACKEND and models/current")

    policies = {
        "production": merge_policy(new_tenant_policy()),
        "default": merge_policy(default_policy()),
    }
    summary = build_summary(rows, backend, policies)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    date = summary["date"]
    stem = f"safety_gold_{args.tag}_{date}" if args.tag else f"safety_gold_{date}"
    report_path = args.out_dir / f"{stem}.md"
    json_path = args.out_dir / f"{stem}.json"
    cases_path = args.out_dir / f"{stem}_cases.csv"
    report_path.write_text(render_markdown(summary, args.csv), encoding="utf-8")
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    write_cases_csv(summary, cases_path)

    print(f"wrote {report_path}")
    print(f"wrote {json_path}")
    print(f"wrote {cases_path}")
    for policy_name in ("production", "default"):
        print(f"\n{policy_name}:")
        for lang in LANGS:
            safety = summary["policies"][policy_name]["languages"][lang]["safety"]
            print(
                f"  {lang}: false-hide {safety['hidden']}/{safety['items']} "
                f"({_pct(safety['false_hide_rate'])}), "
                f"false-review {safety['reviewed']}/{safety['items']} "
                f"({_pct(safety['false_review_rate'])})"
            )


if __name__ == "__main__":
    main()
