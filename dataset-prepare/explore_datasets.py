#!/usr/bin/env python3
"""Explore local vi_dataset/ and en_dataset/ without loading full data into memory.

For each data file:
  - read only 20 sample rows
  - stream the file in chunks to count rows, missing values, and label distributions
  - write a markdown report + json stats

Usage:
  python3 explore_datasets.py
Outputs:
  dataset_exploration_report.md
  dataset_exploration_stats.json
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA_DIRS = [ROOT / "vi_dataset", ROOT / "en_dataset"]
SAMPLE_N = 20
CHUNK_SIZE = 200_000
OUT_MD = ROOT / "dataset_exploration_report.md"
OUT_JSON = ROOT / "dataset_exploration_stats.json"

SKIP_EXTS = {".ipynb", ".py", ".md", ".json", ".txt"}
LABEL_KEYWORDS = (
    "label", "toxic", "spam", "class", "target", "sentiment", "tag",
    "annot", "cate", "type", "level", "hate", "offensive", "score",
)


def sniff_delimiter(path: Path) -> str:
    try:
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            head = f.read(65536)
        dialect = csv.Sniffer().sniff(head, delimiters=",;\t|")
        return dialect.delimiter
    except Exception:
        return ","


def discover_files():
    files = []
    for base in DATA_DIRS:
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.suffix.lower() in SKIP_EXTS:
                continue
            if p.suffix.lower() not in {".csv", ".jsonl", ".parquet"}:
                continue
            # skip parquet when a same-name csv exists (duplicate copy)
            if p.suffix.lower() == ".parquet" and p.with_suffix(".csv").exists():
                continue
            files.append(p)
    return files


def read_sample(path: Path) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".csv":
        sep = sniff_delimiter(path)
        return pd.read_csv(
            path, sep=sep, nrows=SAMPLE_N, low_memory=False,
            on_bad_lines="skip", encoding="utf-8-sig", encoding_errors="replace",
        )
    if ext == ".jsonl":
        rows = []
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
                if len(rows) >= SAMPLE_N:
                    break
        return pd.DataFrame(rows)
    if ext == ".parquet":
        try:
            df = pd.read_parquet(path)
            return df.head(SAMPLE_N).copy()
        except Exception as e:
            print(f"[warn] parquet read failed {path}: {e}", file=sys.stderr)
            return pd.DataFrame()
    return pd.DataFrame()


def candidate_label_cols(sample: pd.DataFrame) -> list[str]:
    cols = []
    for c in sample.columns:
        lname = str(c).lower()
        nunique = sample[c].nunique(dropna=True)
        if any(k in lname for k in LABEL_KEYWORDS) and nunique <= 30:
            cols.append(c)
        elif nunique <= 10:
            cols.append(c)
    return cols


def scan_stream(path: Path, label_cols: list[str], sep: str | None = None):
    """Stream file, return (n_rows, null_counts Counter, label_counters dict, parse_errors)."""
    ext = path.suffix.lower()
    n_rows = 0
    null_counts = Counter()
    label_counter = {c: Counter() for c in label_cols}
    parse_errors = 0

    if ext == ".csv":
        if sep is None:
            sep = sniff_delimiter(path)
        reader = pd.read_csv(
            path, sep=sep, chunksize=CHUNK_SIZE, low_memory=False,
            on_bad_lines="skip", encoding="utf-8-sig", encoding_errors="replace",
        )
        for chunk in reader:
            n_rows += len(chunk)
            null_counts.update(chunk.isna().sum().to_dict())
            for c in label_cols:
                if c in chunk.columns:
                    vc = chunk[c].astype("string").fillna("<NA>").value_counts()
                    label_counter[c].update(vc.to_dict())
        return n_rows, null_counts, label_counter, parse_errors

    if ext == ".jsonl":
        batch = []
        with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    parse_errors += 1
                    continue
                batch.append(obj)
                if len(batch) >= CHUNK_SIZE:
                    n_rows += len(batch)
                    chunk = pd.DataFrame(batch)
                    null_counts.update(chunk.isna().sum().to_dict())
                    for c in label_cols:
                        if c in chunk.columns:
                            vc = chunk[c].astype("string").fillna("<NA>").value_counts()
                            label_counter[c].update(vc.to_dict())
                    batch = []
        if batch:
            n_rows += len(batch)
            chunk = pd.DataFrame(batch)
            null_counts.update(chunk.isna().sum().to_dict())
            for c in label_cols:
                if c in chunk.columns:
                    vc = chunk[c].astype("string").fillna("<NA>").value_counts()
                    label_counter[c].update(vc.to_dict())
        return n_rows, null_counts, label_counter, parse_errors

    if ext == ".parquet":
        try:
            import pyarrow.parquet as pq
            pf = pq.ParquetFile(path)
            n_rows = pf.metadata.num_rows
            for batch in pf.iter_batches(batch_size=CHUNK_SIZE, columns=None):
                chunk = batch.to_pandas()
                null_counts.update(chunk.isna().sum().to_dict())
                for c in label_cols:
                    if c in chunk.columns:
                        vc = chunk[c].astype("string").fillna("<NA>").value_counts()
                        label_counter[c].update(vc.to_dict())
            return n_rows, null_counts, label_counter, parse_errors
        except Exception as e:
            print(f"[warn] parquet scan failed {path}: {e}", file=sys.stderr)
            return n_rows, null_counts, label_counter, parse_errors

    return n_rows, null_counts, label_counter, parse_errors


def truncate(val, limit=160) -> str:
    s = str(val).replace("\n", " ").replace("\r", " ").replace("\t", " ")
    s = " ".join(s.split())
    if len(s) > limit:
        s = s[:limit] + "…"
    return s


def detect_text_col(sample: pd.DataFrame):
    best = None
    best_len = -1
    for c in sample.columns:
        if pd.api.types.is_numeric_dtype(sample[c]) or pd.api.types.is_bool_dtype(sample[c]):
            continue
        try:
            avg = sample[c].dropna().astype(str).str.len().mean()
        except Exception:
            continue
        if pd.notna(avg) and avg > best_len:
            best_len = avg
            best = c
    return best


def explore_file(path: Path):
    rel = path.relative_to(ROOT)
    print(f"\n[explore] {rel} ...", flush=True)
    sample = read_sample(path)
    if sample.empty:
        return {
            "path": str(rel), "format": path.suffix.lstrip("."), "error": "empty/unreadable sample",
            "rows": 0, "columns": [],
        }
    label_cols = candidate_label_cols(sample)
    sep = sniff_delimiter(path) if path.suffix.lower() == ".csv" else None
    n_rows, null_counts, label_counter, parse_errors = scan_stream(path, label_cols, sep)

    text_col = detect_text_col(sample)
    text_len_stats = {}
    if text_col is not None:
        lens = sample[text_col].astype(str).str.len()
        text_len_stats = {
            "mean": round(float(lens.mean()), 1),
            "median": int(lens.median()),
            "min": int(lens.min()),
            "max": int(lens.max()),
        }

    missing_pct = {}
    for c in sample.columns:
        n_null = int(null_counts.get(c, 0))
        missing_pct[str(c)] = round(100.0 * n_null / n_rows, 2) if n_rows else None

    label_dist = {}
    for c, cnt in label_counter.items():
        total = sum(cnt.values()) or 1
        top = cnt.most_common(25)
        label_dist[str(c)] = {
            "n_unique": len(cnt),
            "top": [
                {"value": k, "count": int(v), "pct": round(100.0 * v / total, 2)}
                for k, v in top
            ],
        }

    info = {
        "path": str(rel),
        "format": path.suffix.lstrip("."),
        "size_mb": round(path.stat().st_size / (1024 * 1024), 2),
        "rows": int(n_rows),
        "n_columns": int(len(sample.columns)),
        "columns": [str(c) for c in sample.columns],
        "dtypes": {str(c): str(t) for c, t in sample.dtypes.items()},
        "missing_pct": missing_pct,
        "text_col": text_col,
        "text_len_sample": text_len_stats,
        "label_columns": [str(c) for c in label_cols],
        "label_distributions": label_dist,
        "parse_errors": parse_errors,
    }
    return info, sample


def write_report(items):
    lines = ["# Dataset exploration report", ""]
    lines.append("Generated by `explore_datasets.py`. Stats from a chunked full scan; samples are the first 20 rows only.")
    lines.append("")
    lines.append("## Summary table")
    lines.append("")
    lines.append("| Dataset file | Format | Size (MB) | Rows | Cols | Text col | Label col(s) |")
    lines.append("|---|---|---:|---:|---:|---|---|")
    for info, _ in items:
        lines.append(
            f"| {info['path']} | {info['format']} | {info.get('size_mb', '')} | {info.get('rows', ''):,} | "
            f"{info.get('n_columns', '')} | {info.get('text_col', '')} | {', '.join(info.get('label_columns', []))} |"
        )
    lines.append("")
    for info, sample in items:
        lines.append(f"## {info['path']}")
        lines.append("")
        lines.append(f"- Format: `{info['format']}`, size: {info.get('size_mb', '')} MB, rows: **{info.get('rows', 0):,}**, columns: {info.get('n_columns', 0)}")
        lines.append(f"- Columns: {', '.join('`' + c + '`' for c in info.get('columns', []))}")
        lines.append(f"- Dtypes: {info.get('dtypes', {})}")
        mp = info.get("missing_pct", {})
        if mp:
            lines.append("- Missing %: " + ", ".join(f"`{k}`: {v}%" for k, v in mp.items()))
        if info.get("text_col"):
            lines.append(f"- Text column: `{info['text_col']}`, sample char len: {info.get('text_len_sample')}")
        for lc, dist in info.get("label_distributions", {}).items():
            top_str = ", ".join(f"{t['value']} ({t['count']:,} / {t['pct']}%)" for t in dist["top"][:15])
            more = "" if dist["n_unique"] <= 15 else f" … ({dist['n_unique']} unique values total)"
            lines.append(f"- Label `{lc}`: {top_str}{more}")
        lines.append("")
        lines.append(f"### Sample (first {len(sample)} rows, values truncated)")
        lines.append("")
        if sample is not None and not sample.empty:
            cols = [str(c) for c in sample.columns]
            lines.append("| # | " + " | ".join(c.replace("|", "\\|") for c in cols) + " |")
            lines.append("|---|" + "|".join(["---"] * len(cols)) + "|")
            for i, (_, row) in enumerate(sample.iterrows()):
                vals = [truncate(row[c], 160).replace("|", "\\|") for c in sample.columns]
                lines.append(f"| {i+1} | " + " | ".join(vals) + " |")
        lines.append("")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main():
    files = discover_files()
    print(f"Found {len(files)} data files")
    items = []
    stats = []
    for p in files:
        res = explore_file(p)
        if isinstance(res, tuple):
            info, sample = res
            items.append((info, sample))
            stats.append(info)
        else:
            stats.append(res)
    write_report(items)
    OUT_JSON.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT_MD}")
    print(f"Wrote {OUT_JSON}")
    # concise summary to stdout
    print("\n=== SUMMARY ===")
    for info in stats:
        if "error" in info:
            print(f"{info['path']}: ERROR {info['error']}")
            continue
        labels = "; ".join(
            f"{lc}: " + ", ".join(f"{t['value']}={t['pct']}%" for t in dist["top"][:6])
            for lc, dist in info.get("label_distributions", {}).items()
        )
        print(f"{info['path']} | rows={info['rows']:,} | cols={info['n_columns']} | text={info.get('text_col')} | {labels}")


if __name__ == "__main__":
    main()
