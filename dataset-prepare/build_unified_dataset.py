#!/usr/bin/env python3
"""Build a unified multi-label (toxic, spam) dataset from local vi_dataset + en_dataset.

Design (simplified):
  - Labels: toxic (0/1), spam (0/1) -> class in {clean, toxic_only, spam_only, both}
  - Class balance: cap 64k each for clean / toxic_only / spam_only (main cap 192k),
    plus 8k reserved for LLM-generated `both` later -> 200k max.
    Actual class_target = min(64k, min available class); all 3 classes use that target.
  - VOZ-HSD capped at 50% of vi toxic_only globally and split proportionally; all non-VOZ toxic rows are kept.
  - Unnatural LLM rows filtered heuristically.
  - Domain: e-commerce / platform moderation. English spam uses fake product reviews
    (Flowerly modern-fake-reviews, base variant) + local Deysi/SMS spam; email spam sources removed.
  - Dedup exact normalized text; near-duplicate split by accent-stripped group hash.
  - Group-disjoint stratified 80/10/10 split: final train (including train-only ViHSD repeat
    and unaccented augmentation) = 80%, val = 10%, test = 10%.
  - Vietnamese toxic_only prioritized slightly over English toxic_only (en = 0.9 x vi).

Outputs (dataset_unified/):
  train.csv, val.csv, test.csv, manifest.json, report.md
"""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
VI = ROOT / "vi_dataset"
EN = ROOT / "en_dataset"
MODE = os.environ.get("DATASET_MODE", "balanced").strip().lower()
if MODE not in ("balanced", "natural"):
    raise ValueError(f"Unknown DATASET_MODE={MODE!r}; use 'balanced' or 'natural'")
OUT = ROOT / ("dataset_unified_natural" if MODE == "natural" else "dataset_unified")
OUT.mkdir(exist_ok=True)

SEED = 42
TARGET_TOTAL = 200_000
LLM_BOTH_PER_LANG = 4_000                    # reserved for later LLM `both`
MAIN_TARGET = TARGET_TOTAL - 2 * LLM_BOTH_PER_LANG   # 192,000
CLASS_TARGET = MAIN_TARGET // 3               # 64,000 per class
TRAIN_RATIO = 0.80
VAL_RATIO = 0.10
TEST_RATIO = 0.10
EN_TOXIC_TO_VI_RATIO = 1.30   # base en toxic_only = 1.3 x base vi toxic_only; after vi-only augmentation final vi toxic_only ~55%
VOZ_MAX_SHARE = 0.5
VIHSD_TOXIC_TRAIN_REPEAT = 1   # total copies of ViHSD toxic rows in train (1 = no copy)
UNACCENTED_AUG_RATIO = 0.5    # share of Vietnamese train rows that get an unaccented copy

VOZ_TOXIC_SAMPLE = 12_000
JIGSAW_TOXIC_SAMPLE = 60_000
JIGSAW_CLEAN_SAMPLE = 65_000

PRIORITY = {
    "ViHSD": 1, "ViCTSD": 2, "VITHSD": 3, "ViSpamReviews": 4, "ViSFD": 5,
    "ShopeeReviews": 6, "ShopeeReviewsUnaccented": 7, "Deysi": 8, "SMSSpam": 9,
    "Jigsaw": 10, "AmazonReviews": 11, "vne_dataset": 12, "VOZ-HSD": 13,
    "ViSpamLLM": 14, "ViHamLLM": 15, "FakeReviews": 16, "LLMBoth": 17,
}
OFFICIAL_SOURCES = {"ViCTSD", "ViHSD", "VITHSD", "ViSpamReviews", "ViSFD", "Deysi"}
COLS = ["text", "lang", "source", "toxic", "spam", "toxic_subtype", "spam_subtype", "origin", "orig_split"]

LLM_FILTER_STATS: dict = {}
EXTRA_STATS: dict = {}


# ---------------------------------------------------------------- text utils
def norm_text(s) -> str:
    s = unicodedata.normalize("NFC", str(s)).lower().strip()
    return re.sub(r"\s+", " ", s)


def strip_accents(s: str) -> str:
    s = s.replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def strip_accents_preserve_case(s: str) -> str:
    s = str(s).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def stable_pct(s: str, salt: int) -> int:
    return zlib.crc32((s + "|" + str(salt)).encode("utf-8")) % 100


def add_missing(df: pd.DataFrame) -> pd.DataFrame:
    for c in COLS:
        if c not in df.columns:
            df[c] = ""
    return df[COLS]


def class_of(toxic: pd.Series, spam: pd.Series) -> pd.Series:
    return np.select(
        [(toxic == 1) & (spam == 1), (toxic == 1) & (spam == 0), (toxic == 0) & (spam == 1)],
        ["both", "toxic_only", "spam_only"], default="clean",
    )


# ---------------------------------------------------------------- LLM filter
def is_unnatural_llm(text: str) -> bool:
    """Heuristic filter for unnatural / corrupted LLM-generated Vietnamese text."""
    s = str(text).strip()
    low = s.lower()
    if len(s) < 20:
        return True
    words = re.findall(r"\w+", low)
    if len(words) <= 3:
        return True
    non_alnum = sum(not (ch.isalnum() or ch.isspace()) for ch in s) / max(1, len(s))
    if non_alnum > 0.35:
        return True
    if re.search(r"([^\w\s])\1{4,}", s) or re.search(r"([A-Za-zÀ-ỹ])\1{4,}", s):
        return True
    if re.search(r"\b(\w+)(?:\s+\1){2,}\b", s, flags=re.I):
        return True
    if len(words) >= 8 and len(set(words)) / len(words) < 0.45:
        return True
    if re.search(r"\b\w\b(?:\s+\b\w\b){2,}", s):
        return True
    if "chất vải" in low:                                  # repeated generation artifact
        return True
    if "<|" in s or "im_start" in low or "im_end" in low:  # chat template leakage
        return True
    return False


def filter_llm_df(df: pd.DataFrame, source: str) -> pd.DataFrame:
    bad = df["text"].astype(str).map(is_unnatural_llm)
    LLM_FILTER_STATS[source] = {
        "before": int(len(df)), "removed": int(bad.sum()), "kept": int((~bad).sum()),
    }
    return df.loc[~bad].copy()


# ---------------------------------------------------------------- loaders: vi
def load_victsd() -> pd.DataFrame:
    df = pd.read_csv(VI / "ViCTSD.csv")
    toxic = (df["Toxicity"].astype(int) >= 1).astype(int)
    return add_missing(pd.DataFrame({
        "text": df["Comment"], "lang": "vi", "source": "ViCTSD",
        "toxic": toxic, "spam": 0,
        "toxic_subtype": np.where(toxic == 1, "toxic", ""),
        "spam_subtype": "", "origin": "human", "orig_split": df["type"].astype(str),
    }))


def load_vihsd() -> pd.DataFrame:
    parts = []
    for split_name in ["train", "dev", "test"]:
        df = pd.read_csv(VI / "VIHSD" / f"{split_name}.csv")
        label = df["label_id"].astype(int)
        toxic = (label > 0).astype(int)
        subtype = label.map({0: "", 1: "offensive", 2: "toxic"}).fillna("")
        parts.append(add_missing(pd.DataFrame({
            "text": df["free_text"], "lang": "vi", "source": "ViHSD",
            "toxic": toxic, "spam": 0, "toxic_subtype": subtype,
            "spam_subtype": "", "origin": "human", "orig_split": split_name,
        })))
    return pd.concat(parts, ignore_index=True)


def load_vithsd() -> pd.DataFrame:
    df = pd.read_csv(VI / "VITHSD.csv")
    aspects = ["individual", "groups", "religion/creed", "race/ethnicity", "politics"]
    sev = df[aspects].max(axis=1).astype(int)
    toxic = (sev >= 2).astype(int)
    subtype = df[aspects].apply(
        lambda row: "" if max(row) < 2 else "+".join(a for a in aspects if row[a] >= 2), axis=1
    )
    return add_missing(pd.DataFrame({
        "text": df["content"], "lang": "vi", "source": "VITHSD",
        "toxic": toxic, "spam": 0, "toxic_subtype": subtype,
        "spam_subtype": "", "origin": "human", "orig_split": df["type"].astype(str),
    }))


def load_vispam() -> pd.DataFrame:
    df = pd.read_csv(VI / "ViSpamReviews.csv")
    spam = (df["Label"].astype(int) != 0).astype(int)
    return add_missing(pd.DataFrame({
        "text": df["Comment"], "lang": "vi", "source": "ViSpamReviews",
        "toxic": 0, "spam": spam, "toxic_subtype": "",
        "spam_subtype": np.where(spam == 1, "type_" + df["SpamLabel"].astype(str), ""),
        "origin": "human", "orig_split": df["type"].astype(str),
    }))


def load_visfd() -> pd.DataFrame:
    df = pd.read_csv(VI / "ViSFD.csv")
    return add_missing(pd.DataFrame({
        "text": df["comment"], "lang": "vi", "source": "ViSFD",
        "toxic": 0, "spam": 0, "toxic_subtype": "", "spam_subtype": "",
        "origin": "human", "orig_split": df["type"].astype(str),
    }))


def load_shopee() -> pd.DataFrame:
    parts = []
    shopee_dir = VI / "Shopee Vietnamese Product Reviews Sentiment"
    for fname, source in [
        ("shopee_reviews_dataset.jsonl", "ShopeeReviews"),
        ("aug_unaccented_reviews.jsonl", "ShopeeReviewsUnaccented"),
    ]:
        df = pd.read_json(shopee_dir / fname, lines=True)
        parts.append(add_missing(pd.DataFrame({
            "text": df["review"], "lang": "vi", "source": source,
            "toxic": 0, "spam": 0, "toxic_subtype": "", "spam_subtype": "",
            "origin": "human", "orig_split": "",
        })))
    return pd.concat(parts, ignore_index=True)


def load_vne() -> pd.DataFrame:
    df = pd.read_csv(VI / "vne_dataset.csv")
    toxic = (df["label"].astype(str) == "toxic").astype(int)
    return add_missing(pd.DataFrame({
        "text": df["comment"], "lang": "vi", "source": "vne_dataset",
        "toxic": toxic, "spam": 0,
        "toxic_subtype": np.where(toxic == 1, df["category"].astype(str), ""),
        "spam_subtype": "", "origin": "synthetic", "orig_split": "",
    }))


def load_vispam_llm() -> pd.DataFrame:
    df = filter_llm_df(pd.read_csv(VI / "vietnamese_spam_dataset_kaggle.csv"), "ViSpamLLM")
    spam = (df["label"].astype(str).str.strip().str.lower() == "spam").astype(int)
    return add_missing(pd.DataFrame({
        "text": df["text"], "lang": "vi", "source": "ViSpamLLM",
        "toxic": 0, "spam": spam, "toxic_subtype": "",
        "spam_subtype": np.where(spam == 1, df["category"].astype(str), ""),
        "origin": "llm", "orig_split": "",
    }))


def load_viham_llm() -> pd.DataFrame:
    df = filter_llm_df(pd.read_csv(VI / "vietnamese_ham_dataset.csv"), "ViHamLLM")
    return add_missing(pd.DataFrame({
        "text": df["text"], "lang": "vi", "source": "ViHamLLM",
        "toxic": 0, "spam": 0, "toxic_subtype": "", "spam_subtype": "",
        "origin": "llm", "orig_split": "",
    }))


def load_llm_both() -> pd.DataFrame:
    """Load LLM-generated `both` rows from both_dataset.csv (produced by generate_both_llm.ipynb)."""
    candidates = [ROOT / "both_dataset.csv", OUT / "both_dataset.csv",
                  ROOT / "both_dataset" / "both_dataset.csv"]
    paths = [p for p in candidates if p.exists()]
    if not paths:
        paths = sorted(ROOT.glob("**/both_dataset*.csv"))

    if not paths:
        EXTRA_STATS["llm_both_loaded"] = False
        EXTRA_STATS["llm_both_files"] = []
        print("[load] LLMBoth: both_dataset.csv not found, skipping", flush=True)
        return add_missing(pd.DataFrame({"text": []}))

    frames = []
    for p in paths:
        d = pd.read_csv(p, dtype={"text": str, "lang": str, "source": str, "origin": str},
                        keep_default_na=False)
        if "text" not in d.columns:
            continue
        d["source"] = "LLMBoth"
        d["toxic"] = 1
        d["spam"] = 1
        d["origin"] = d.get("origin", "llm").replace("", "llm") if "origin" in d.columns else "llm"
        d["orig_split"] = ""
        d["lang"] = d.get("lang", "").astype(str).str.strip().str.lower()
        frames.append(add_missing(d))

    if not frames:
        EXTRA_STATS["llm_both_loaded"] = False
        EXTRA_STATS["llm_both_files"] = []
        print("[load] LLMBoth: no usable rows, skipping", flush=True)
        return add_missing(pd.DataFrame({"text": []}))

    out = pd.concat(frames, ignore_index=True)
    out = filter_llm_df(out, "LLMBoth")
    EXTRA_STATS["llm_both_loaded"] = True
    EXTRA_STATS["llm_both_files"] = [str(p.relative_to(ROOT)) for p in paths]
    EXTRA_STATS["llm_both_per_lang_raw"] = out["lang"].value_counts().to_dict()
    print(f"[load] LLMBoth: {len(out):,} rows ({out['lang'].value_counts().to_dict()})", flush=True)
    return out


# ---------------------------------------------------------------- loaders: en
def load_deysi() -> pd.DataFrame:
    parts = []
    base = EN / "Deysi-spam-detection-dataset"
    for fname, split_name in [
        ("train-00000-of-00001-daf190ce720b3dbb.csv", "train"),
        ("test-00000-of-00001-fa9b3e8ade89a333.csv", "test"),
    ]:
        df = pd.read_csv(base / fname)
        spam = (df["label"].astype(str).str.strip().str.lower() == "spam").astype(int)
        parts.append(add_missing(pd.DataFrame({
            "text": df["text"], "lang": "en", "source": "Deysi",
            "toxic": 0, "spam": spam, "toxic_subtype": "",
            "spam_subtype": np.where(spam == 1, "spam", ""),
            "origin": "unknown", "orig_split": split_name,
        })))
    return pd.concat(parts, ignore_index=True)


def load_sms() -> pd.DataFrame:
    df = pd.read_csv(EN / "ucirvine__sms_spam" / "train-00000-of-00001.csv")
    spam = (df["label"].astype(int) == 1).astype(int)
    return add_missing(pd.DataFrame({
        "text": df["sms"], "lang": "en", "source": "SMSSpam",
        "toxic": 0, "spam": spam, "toxic_subtype": "",
        "spam_subtype": np.where(spam == 1, "spam", ""),
        "origin": "human", "orig_split": "",
    }))


def load_amazon() -> pd.DataFrame:
    df = pd.read_csv(EN / "amazon-spam-reviews" / "amazon-spam-reviews.csv",
                     usecols=["reviewText", "reviewerID"])
    out = add_missing(pd.DataFrame({
        "text": df["reviewText"].fillna("").astype(str), "lang": "en", "source": "AmazonReviews",
        "toxic": 0, "spam": 0, "toxic_subtype": "", "spam_subtype": "",
        "origin": "human", "orig_split": "",
    }))
    out["reviewer_id"] = df["reviewerID"].astype(str).values
    return out


def load_fake_reviews() -> pd.DataFrame:
    """Flowerly modern-fake-reviews (base variant): CG = fake review (spam), OR = real review (clean)."""
    import polars as pl

    paths = sorted((EN / "fake_reviews").glob("base_*.parquet"))
    raw = pd.DataFrame(pl.concat([pl.read_parquet(p).select(["text_", "label"])
                                  for p in paths]).to_dicts())
    raw = raw[raw["text_"].notna()].copy()
    is_spam = (raw["label"].astype(str).str.upper() == "CG").astype(int)
    out = add_missing(pd.DataFrame({
        "text": raw["text_"].astype(str),
        "lang": "en", "source": "FakeReviews", "toxic": 0, "spam": is_spam,
        "toxic_subtype": "",
        "spam_subtype": np.where(is_spam == 1, "fake_review", ""),
        "origin": np.where(is_spam == 1, "llm", "human"),
        "orig_split": "",
    }))
    EXTRA_STATS["FakeReviews_raw_rows"] = int(len(out))
    EXTRA_STATS["FakeReviews_raw_spam"] = int(is_spam.sum())
    print(f"[load] FakeReviews: {len(out):,} rows ({int(is_spam.sum()):,} fake/spam)", flush=True)
    return out


# ---------------------------------------------------------------- big streaming files
def reservoir_append(res: list, item, seen: int, k: int, rng):
    if len(res) < k:
        res.append(item)
    else:
        j = int(rng.integers(0, seen))
        if j < k:
            res[j] = item


def load_voz_sample() -> pd.DataFrame:
    print("[load] VOZ-HSD streaming reservoir sample ...", flush=True)
    rng = np.random.default_rng(SEED)
    res, seen = [], 0
    for chunk in pd.read_csv(VI / "VOZ-HSD.csv", chunksize=200_000, usecols=["texts", "labels"],
                             low_memory=False, on_bad_lines="skip",
                             encoding="utf-8-sig", encoding_errors="replace"):
        sub = chunk[chunk["labels"] == 1]
        for t in sub["texts"].astype(str).tolist():
            seen += 1
            reservoir_append(res, t, seen, VOZ_TOXIC_SAMPLE, rng)
    df = pd.DataFrame({"text": res})
    df["lang"] = "vi"; df["source"] = "VOZ-HSD"; df["toxic"] = 1; df["spam"] = 0
    df["toxic_subtype"] = "toxic"; df["spam_subtype"] = ""; df["origin"] = "weak"; df["orig_split"] = ""
    print(f"[load] VOZ-HSD sampled {len(df):,} toxic rows", flush=True)
    return add_missing(df)


def load_jigsaw_sample() -> pd.DataFrame:
    print("[load] Jigsaw streaming reservoir sample ...", flush=True)
    cols = ["comment_text", "target", "severe_toxicity", "obscene", "identity_attack", "insult", "threat"]
    sub_cols = ["severe_toxicity", "obscene", "identity_attack", "insult", "threat"]
    rng = np.random.default_rng(SEED)
    tox_res, cln_res = [], []
    tox_seen = cln_seen = 0
    for chunk in pd.read_csv(EN / "jigsaw" / "train.csv", chunksize=100_000, usecols=cols,
                             low_memory=False, on_bad_lines="skip",
                             encoding="utf-8-sig", encoding_errors="replace"):
        for row in chunk[chunk["target"] >= 0.5].itertuples(index=False):
            tox_seen += 1
            subs = [c for c in sub_cols if getattr(row, c) >= 0.5]
            reservoir_append(tox_res, (row.comment_text, "+".join(subs) if subs else "toxic"),
                             tox_seen, JIGSAW_TOXIC_SAMPLE, rng)
        for row in chunk[chunk["target"] == 0.0].itertuples(index=False):
            cln_seen += 1
            reservoir_append(cln_res, row.comment_text, cln_seen, JIGSAW_CLEAN_SAMPLE, rng)
    dft = pd.DataFrame(tox_res, columns=["text", "toxic_subtype"])
    dft["lang"] = "en"; dft["source"] = "Jigsaw"; dft["toxic"] = 1; dft["spam"] = 0
    dft["spam_subtype"] = ""; dft["origin"] = "human"; dft["orig_split"] = ""
    dfc = pd.DataFrame(cln_res, columns=["text"])
    dfc["lang"] = "en"; dfc["source"] = "Jigsaw"; dfc["toxic"] = 0; dfc["spam"] = 0
    dfc["toxic_subtype"] = ""; dfc["spam_subtype"] = ""; dfc["origin"] = "human"; dfc["orig_split"] = ""
    out = pd.concat([dft, dfc], ignore_index=True)
    print(f"[load] Jigsaw sampled toxic={len(dft):,} clean={len(dfc):,}", flush=True)
    return add_missing(out)


# ---------------------------------------------------------------- sampling
def allocate_sqrt(counts: dict, n: int) -> dict:
    """Allocate n items across sources ~sqrt(count), capped by count."""
    if n >= sum(counts.values()):
        return dict(counts)
    alloc = {s: 0 for s in counts}
    remaining = n
    while remaining > 0:
        active = {s: counts[s] - alloc[s] for s in counts if counts[s] - alloc[s] > 0}
        if not active:
            break
        w = {s: math.sqrt(counts[s]) for s in active}
        tw = sum(w.values())
        raw = {s: remaining * w[s] / tw for s in active}
        add = {s: min(active[s], int(math.floor(raw[s]))) for s in active}
        if sum(add.values()) == 0:
            add[max(active, key=lambda s: raw[s])] = 1
        left = remaining - sum(add.values())
        if left > 0:
            for s in sorted(active, key=lambda s: raw[s] - math.floor(raw[s]), reverse=True):
                if left == 0:
                    break
                if add[s] < active[s]:
                    add[s] += 1
                    left -= 1
        for s, v in add.items():
            alloc[s] += v
        remaining = n - sum(alloc.values())
    return alloc


def weighted_sample(df: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    if n <= 0 or df.empty:
        return df.iloc[0:0].copy()
    if n >= len(df):
        return df.copy()
    alloc = allocate_sqrt(df["source"].value_counts().to_dict(), n)
    parts = []
    for src, ns in alloc.items():
        if ns <= 0:
            continue
        s_seed = (seed + zlib.crc32(str(src).encode("utf-8"))) % (2 ** 31 - 1)
        parts.append(df[df["source"] == src].sample(n=ns, random_state=s_seed))
    return pd.concat(parts)


# ---------------------------------------------------------------- main
def main():
    print("== Loading datasets ==", flush=True)
    frames = [
        load_victsd(), load_vihsd(), load_vithsd(), load_vispam(), load_visfd(),
        load_shopee(), load_vne(), load_vispam_llm(), load_viham_llm(), load_llm_both(),
        load_deysi(), load_sms(), load_amazon(), load_fake_reviews(),
        load_voz_sample(), load_jigsaw_sample(),
    ]
    df = pd.concat(frames, ignore_index=True, sort=False)
    print(f"Raw rows (before dedup): {len(df):,}", flush=True)

    # ---- normalize + dedup
    df["text"] = df["text"].fillna("").astype(str)
    df["text_norm"] = df["text"].map(norm_text)
    raw_n = len(df)
    df = df[df["text_norm"].str.len() > 0].copy()
    empty_dropped = raw_n - len(df)
    df["group_key"] = df["text_norm"].map(strip_accents)
    if "reviewer_id" in df.columns:  # Amazon: same reviewer stays in one split
        amz = df["source"] == "AmazonReviews"
        df.loc[amz, "group_key"] = "amz_" + df.loc[amz, "reviewer_id"].fillna("nan").astype(str)

    dup_mask = df.duplicated("text_norm", keep=False)
    if dup_mask.any():
        conflict = df[dup_mask].groupby("text_norm")[["toxic", "spam"]].nunique()
        conflict_count = int(((conflict["toxic"] > 1) | (conflict["spam"] > 1)).sum())
    else:
        conflict_count = 0

    df["priority"] = df["source"].map(PRIORITY).fillna(99).astype(int)
    df = df.sort_values("priority", kind="stable")
    before_dedup = len(df)
    df = df.drop_duplicates("text_norm", keep="first").copy()
    dedup_removed = before_dedup - len(df)
    df["class"] = class_of(df["toxic"], df["spam"])
    print(f"After dedup: {len(df):,} (removed {dedup_removed:,}, empty {empty_dropped:,}, conflicts {conflict_count})", flush=True)

    # ---- VOZ-HSD cap: keep VOZ <= VOZ_MAX_SHARE of vi toxic_only (global, then split-balanced)
    voz_vi = df[(df["lang"] == "vi") & (df["class"] == "toxic_only")
                & (df["source"] == "VOZ-HSD")]
    nonvoz_vi = df[(df["lang"] == "vi") & (df["class"] == "toxic_only")
                   & (df["source"] != "VOZ-HSD")]
    voz_cap_ratio = VOZ_MAX_SHARE / max(1e-9, (1.0 - VOZ_MAX_SHARE))
    voz_keep_n = min(len(voz_vi), int(round(len(nonvoz_vi) * voz_cap_ratio)))
    dropped_voz_idx = []
    if len(voz_vi) > voz_keep_n:
        keep_voz_idx = voz_vi.sample(n=voz_keep_n, random_state=SEED + 101).index
        dropped_voz_idx = voz_vi.index.difference(keep_voz_idx)
    avail_df = df.drop(index=dropped_voz_idx) if len(dropped_voz_idx) else df
    EXTRA_STATS["voz_cap"] = {
        "max_share": VOZ_MAX_SHARE,
        "non_voz_vi_toxic": int(len(nonvoz_vi)),
        "voz_vi_toxic_raw": int(len(voz_vi)),
        "voz_kept": int(voz_keep_n),
        "voz_dropped": int(len(dropped_voz_idx)),
    }

    # ---- availability + class targets (vi toxic prioritized slightly over en toxic)
    avail = {(l, c): int(((avail_df["lang"] == l) & (avail_df["class"] == c)).sum())
             for l in ["vi", "en"] for c in ["clean", "toxic_only", "spam_only", "both"]}
    vi_tox_avail = avail[("vi", "toxic_only")]
    en_tox_avail = avail[("en", "toxic_only")]
    vi_tox_take = vi_tox_avail
    en_tox_take = min(en_tox_avail, int(round(vi_tox_take * EN_TOXIC_TO_VI_RATIO)))
    toxic_target = vi_tox_take + en_tox_take
    class_target = toxic_target
    EXTRA_STATS["vi_toxic_priority"] = {
        "en_to_vi_ratio": EN_TOXIC_TO_VI_RATIO,
        "vi_toxic_available": int(vi_tox_avail),
        "en_toxic_available": int(en_tox_avail),
        "vi_toxic_take": int(vi_tox_take),
        "en_toxic_take": int(en_tox_take),
        "vi_share_in_toxic_only": round(vi_tox_take / max(1, toxic_target), 4),
    }

    targets = {
        ("vi", "toxic_only"): vi_tox_take,
        ("en", "toxic_only"): en_tox_take,
    }
    for cls in ["clean", "spam_only"]:
        vi_take = min(avail[("vi", cls)], class_target // 2)
        en_take = class_target - vi_take
        if en_take > avail[("en", cls)]:
            en_take = avail[("en", cls)]
            vi_take = min(avail[("vi", cls)], class_target - en_take)
        targets[("vi", cls)] = vi_take
        targets[("en", cls)] = en_take
    for lang in ["vi", "en"]:
        targets[(lang, "both")] = min(LLM_BOTH_PER_LANG, avail[(lang, "both")])

    # ---- select rows per (lang, class)
    selected_parts = []
    combo_idx = 0
    for lang in ["vi", "en"]:
        for cls in ["clean", "toxic_only", "spam_only", "both"]:
            combo_idx += 1
            target = targets[(lang, cls)]
            if target <= 0:
                continue
            sub = avail_df[(avail_df["lang"] == lang) & (avail_df["class"] == cls)]
            if target >= len(sub):
                sel = sub.copy()
            else:
                sel = weighted_sample(sub, target, SEED + combo_idx * 10).copy()
            selected_parts.append(sel)
    sel_df = pd.concat(selected_parts, ignore_index=True)

    # split stratum: keep VOZ / non-VOZ vi toxic balanced in every split
    sel_df["split_stratum"] = sel_df["lang"] + "|" + sel_df["class"]
    vi_tox_mask = (sel_df["lang"] == "vi") & (sel_df["class"] == "toxic_only")
    sel_df.loc[vi_tox_mask & (sel_df["source"] == "VOZ-HSD"), "split_stratum"] += "|voz"
    sel_df.loc[vi_tox_mask & (sel_df["source"] != "VOZ-HSD"), "split_stratum"] += "|nonvoz"
    sel_df["aug"] = ""
    EXTRA_STATS["cross_stratum_groups"] = int(
        (sel_df.groupby("group_key")["split_stratum"].nunique() > 1).sum())

    # group-level table for leak-free splitting
    groups = sel_df.groupby("group_key").agg(
        size=("split_stratum", "size"),
        stratum=("split_stratum", lambda s: s.mode().iat[0]),
    ).reset_index()
    groups["_hash"] = [zlib.crc32((str(g) + f"|{SEED}").encode("utf-8"))
                       for g in groups["group_key"]]

    def assign_splits(gdf: pd.DataFrame, frac_train: dict) -> dict:
        out = {}
        for stratum, sg in gdf.groupby("stratum"):
            ftr = float(frac_train.get(stratum, TRAIN_RATIO))
            fva = (1.0 - ftr) / 2.0
            ftest = fva
            sg = sg.sort_values("_hash")
            total = float(sg["size"].sum())
            if total <= 0:
                continue
            cum = 0.0
            for g, sz in zip(sg["group_key"].values, sg["size"].values):
                mid = (cum + sz / 2.0) / total
                if mid < ftest:
                    out[g] = "test"
                elif mid < ftest + fva:
                    out[g] = "val"
                else:
                    out[g] = "train"
                cum += sz
        return out

    def augment_train(base_train: pd.DataFrame, forbidden_texts: set):
        tr = base_train.reset_index(drop=True).copy()
        vihsd_mask = (tr["source"] == "ViHSD") & (tr["toxic"] == 1)
        vihsd_rows = tr[vihsd_mask].copy()
        dups = []
        for _rep in range(1, VIHSD_TOXIC_TRAIN_REPEAT):
            dup = vihsd_rows.copy()
            dup["aug"] = ""
            dups.append(dup)
        repeat_added = int(sum(len(d) for d in dups))
        tr_rep = pd.concat([tr] + dups, ignore_index=True) if dups else tr.copy()

        vi_mask = tr_rep["lang"] == "vi"
        vi_sample = tr_rep[vi_mask].sample(frac=UNACCENTED_AUG_RATIO, random_state=SEED).copy()
        vi_sampled_total = int(len(vi_sample))
        vi_sample["text"] = vi_sample["text"].astype(str).map(strip_accents_preserve_case)
        changed = (vi_sample["text"].astype(str).values
                   != tr_rep.loc[vi_sample.index, "text"].astype(str).values)
        skipped_already = int((~changed).sum())
        vi_sample = vi_sample.loc[changed].copy()
        vi_sample["aug"] = "unaccented"
        vi_created = int(len(vi_sample))
        vi_sample["text_norm"] = vi_sample["text"].map(norm_text)

        # leakage guard: augmented text must not collide with val/test or other train rows
        existing_texts = set(tr_rep["text_norm"].astype(str)) | set(forbidden_texts)
        collide = vi_sample["text_norm"].isin(existing_texts)
        dup_within = vi_sample["text_norm"].duplicated(keep="first")
        keep_aug = (~collide) & (~dup_within)
        dropped_leak = int((collide & ~dup_within).sum())
        dropped_dup = int(dup_within.sum())
        vi_sample = vi_sample.loc[keep_aug].copy()
        unaccented_added = int(len(vi_sample))

        out = pd.concat([tr_rep, vi_sample], ignore_index=True) if len(vi_sample) else tr_rep
        stats = {
            "vihsd_toxic_before": int(vihsd_mask.sum()),
            "vihsd_repeat_added": repeat_added,
            "vi_train_rows_before_unaccented": int(vi_mask.sum()),
            "unaccented_sampled": vi_sampled_total,
            "unaccented_created": vi_created,
            "unaccented_skipped_already_unaccented": skipped_already,
            "unaccented_dropped_duplicate_text": dropped_dup,
            "unaccented_dropped_val_test_leak": dropped_leak,
            "unaccented_added": unaccented_added,
        }
        return out, stats

    # ---- iterate per-stratum train fraction so FINAL splits (after train-only augmentation) are 80/10/10
    strata = sorted(groups["stratum"].unique())
    a_by_stratum = {s: 0.0 for s in strata}
    aug_stats = {}
    iter_info = []
    base_train = base_val = base_test = None
    for it in range(6):
        frac_train = {}
        for s in strata:
            a = max(0.0, a_by_stratum.get(s, 0.0))
            f = TRAIN_RATIO / (1.0 + (1.0 - TRAIN_RATIO) * a)
            frac_train[s] = float(min(0.95, max(0.55, f)))
        assign = assign_splits(groups, frac_train)
        sel_df["split"] = sel_df["group_key"].map(assign)
        base_train = sel_df[sel_df["split"] == "train"].copy()
        base_val = sel_df[sel_df["split"] == "val"].copy()
        base_test = sel_df[sel_df["split"] == "test"].copy()
        forbidden = set(base_val["text_norm"].astype(str)) | set(base_test["text_norm"].astype(str))
        aug_train, aug_stats = augment_train(base_train, forbidden)
        cnt_base = base_train["split_stratum"].value_counts()
        cnt_aug = aug_train["split_stratum"].value_counts()
        new_a = {}
        for s in strata:
            b = int(cnt_base.get(s, 0))
            added = int(cnt_aug.get(s, 0)) - b
            new_a[s] = (added / b) if b > 0 else 0.0
        ntr, nva, nte = len(aug_train), len(base_val), len(base_test)
        ntot = max(1, ntr + nva + nte)
        iter_info.append({
            "iter": it,
            "ratios": {"train": round(ntr / ntot, 4), "val": round(nva / ntot, 4),
                       "test": round(nte / ntot, 4)},
            "max_a_shift": round(max(abs(new_a[s] - a_by_stratum[s]) for s in strata), 4),
        })
        prev_a = dict(a_by_stratum)
        a_by_stratum = new_a
        if it > 0 and max(abs(a_by_stratum[s] - prev_a[s]) for s in strata) < 0.005:
            break

    EXTRA_STATS["split_iterations"] = iter_info
    EXTRA_STATS["aug_factor_by_stratum"] = {s: round(v, 4) for s, v in a_by_stratum.items()}

    # ---- leakage checks on final raw splits (train includes augmented rows)
    final_train_raw = aug_train.reset_index(drop=True)
    final_val_raw = base_val.reset_index(drop=True)
    final_test_raw = base_test.reset_index(drop=True)

    train_groups = set(final_train_raw["group_key"])
    val_groups = set(final_val_raw["group_key"])
    test_groups = set(final_test_raw["group_key"])
    leak_checks = {
        "train_val_group_overlap": len(train_groups & val_groups),
        "train_test_group_overlap": len(train_groups & test_groups),
        "val_test_group_overlap": len(val_groups & test_groups),
    }
    split_texts = {
        "train": set(final_train_raw["text_norm"].astype(str)),
        "val": set(final_val_raw["text_norm"].astype(str)),
        "test": set(final_test_raw["text_norm"].astype(str)),
    }
    exact_overlap_checks = {}
    for a, b in [("train", "val"), ("train", "test"), ("val", "test")]:
        exact_overlap_checks[f"{a}_{b}_exact_text_overlap"] = int(
            len(split_texts[a] & split_texts[b]))

    # ---- write outputs
    out_cols = ["id", "text", "lang", "source", "toxic", "spam", "class",
                "toxic_subtype", "spam_subtype", "origin", "orig_split", "split", "aug"]

    def finalize(d: pd.DataFrame, prefix: str) -> pd.DataFrame:
        d = d.copy().reset_index(drop=True)
        d["id"] = [f"{prefix}_{i:07d}" for i in range(len(d))]
        d["toxic"] = d["toxic"].fillna(0).astype(int)
        d["spam"] = d["spam"].fillna(0).astype(int)
        for c in ["lang", "source", "class", "toxic_subtype", "spam_subtype",
                  "origin", "orig_split", "split"]:
            d[c] = d[c].fillna("").astype(str)
        if "aug" not in d.columns:
            d["aug"] = ""
        d["aug"] = d["aug"].fillna("").astype(str)
        return d[out_cols]

    train_df = finalize(final_train_raw, "tr")
    val_df = finalize(final_val_raw, "va")
    test_df = finalize(final_test_raw, "te")

    for name, d in [("train", train_df), ("val", val_df), ("test", test_df)]:
        d.to_csv(OUT / f"{name}.csv", index=False)
    for legacy in ["test_domain.csv", "test_domain_balanced.csv", "test_domain_balanced.README.md"]:
        p = OUT / legacy
        if p.exists():
            p.unlink()

    # ---- manifest + report
    current_total = int(len(train_df) + len(val_df) + len(test_df))
    both_selected = int(sum(v for (l, c), v in targets.items() if c == "both"))
    both_reserve_missing = max(0, 2 * LLM_BOTH_PER_LANG - both_selected)
    planned_total = current_total + both_reserve_missing
    remaining_to_target = max(0, TARGET_TOTAL - planned_total)

    split_counts_report = {}
    for lang in ["vi", "en"]:
        for cls in ["clean", "toxic_only", "spam_only", "both"]:
            m = (final_train_raw["lang"] == lang) & (final_train_raw["class"] == cls)
            mv = (final_val_raw["lang"] == lang) & (final_val_raw["class"] == cls)
            mt = (final_test_raw["lang"] == lang) & (final_test_raw["class"] == cls)
            mb = (base_train["lang"] == lang) & (base_train["class"] == cls)
            split_counts_report[(lang, cls)] = {
                "available": avail[(lang, cls)],
                "target": targets[(lang, cls)],
                "train_base": int(mb.sum()),
                "train": int(m.sum()),
                "val": int(mv.sum()),
                "test": int(mt.sum()),
            }

    outputs = {"train": len(train_df), "val": len(val_df), "test": len(test_df)}
    output_ratios = {k: round(v / max(1, current_total), 4) for k, v in outputs.items()}
    final_tox = pd.concat([final_train_raw, final_val_raw, final_test_raw], ignore_index=True)
    final_tox = final_tox[final_tox["class"] == "toxic_only"]
    fvi_tox = int((final_tox["lang"] == "vi").sum())
    fen_tox = int((final_tox["lang"] == "en").sum())
    EXTRA_STATS["vi_toxic_priority"]["final_vi_toxic_only"] = fvi_tox
    EXTRA_STATS["vi_toxic_priority"]["final_en_toxic_only"] = fen_tox
    EXTRA_STATS["vi_toxic_priority"]["final_vi_share_in_toxic_only"] = round(
        fvi_tox / max(1, fvi_tox + fen_tox), 4)

    manifest = {
        "mode": MODE,
        "seed": SEED,
        "target_total": TARGET_TOTAL,
        "class_target": int(class_target) if class_target is not None else None,
        "llm_both_plan": {l: LLM_BOTH_PER_LANG for l in ["vi", "en"]},
        "llm_both_loaded": bool(EXTRA_STATS.get("llm_both_loaded", False)),
        "llm_both_selected": {f"{l}/both": int(targets[(l, "both")]) for l in ["vi", "en"]},
        "llm_both_files": EXTRA_STATS.get("llm_both_files", []),
        "split_ratio_target": {"train": TRAIN_RATIO, "val": VAL_RATIO, "test": TEST_RATIO},
        "train_ratio": TRAIN_RATIO,
        "val_ratio": VAL_RATIO,
        "test_ratio": TEST_RATIO,
        "raw_rows": int(raw_n),
        "empty_dropped": int(empty_dropped),
        "dedup_removed": int(dedup_removed),
        "label_conflicts_among_duplicates": conflict_count,
        "leak_checks": leak_checks,
        "exact_overlap_checks": exact_overlap_checks,
        "outputs": outputs,
        "output_ratios": output_ratios,
        "vihsd_toxic_train_oversample": {
            "repeat": VIHSD_TOXIC_TRAIN_REPEAT,
            "before": aug_stats.get("vihsd_toxic_before", 0),
            "added": aug_stats.get("vihsd_repeat_added", 0),
            "after": aug_stats.get("vihsd_toxic_before", 0) + aug_stats.get("vihsd_repeat_added", 0),
        },
        "unaccented_augmentation": {
            "ratio": UNACCENTED_AUG_RATIO,
            "seed": SEED,
            "vi_train_rows": aug_stats.get("vi_train_rows_before_unaccented", 0),
            "sampled": aug_stats.get("unaccented_sampled", 0),
            "created": aug_stats.get("unaccented_created", 0),
            "dropped_duplicate_text": aug_stats.get("unaccented_dropped_duplicate_text", 0),
            "dropped_val_test_leak": aug_stats.get("unaccented_dropped_val_test_leak", 0),
            "added": aug_stats.get("unaccented_added", 0),
            "skipped_already_unaccented": aug_stats.get("unaccented_skipped_already_unaccented", 0),
        },
        "current_total_main_splits": current_total,
        "planned_total_after_both": planned_total,
        "remaining_to_target_after_both": remaining_to_target,
        "targets": {f"{l}/{c}": int(v) for (l, c), v in targets.items()},
        "balance_report": {f"{l}/{c}": v for (l, c), v in split_counts_report.items()},
        "split_class_counts": {
            name: df["class"].value_counts().to_dict()
            for name, df in [("train", train_df), ("val", val_df), ("test", test_df)]
        },
        "split_lang_counts": {
            name: df["lang"].value_counts().to_dict()
            for name, df in [("train", train_df), ("val", val_df), ("test", test_df)]
        },
        "llm_filter_stats": LLM_FILTER_STATS,
        "extra_stats": EXTRA_STATS,
        "source_counts_train": train_df["source"].value_counts().to_dict(),
        "source_counts_val": val_df["source"].value_counts().to_dict(),
        "source_counts_test": test_df["source"].value_counts().to_dict(),
        "label_mapping": {
            "ViCTSD": "toxic = Toxicity >= 1; spam = 0",
            "VIHSD": "toxic = label_id in {1,2} (subtype offensive/toxic); spam = 0",
            "VITHSD": "toxic = max(5 aspects) >= 2 (mostly duplicate of VIHSD); spam = 0",
            "VOZ-HSD": "toxic = labels == 1, weak label, capped at 50% of vi toxic_only; spam = 0",
            "vne_dataset": "toxic = label == 'toxic' (synthetic-style); spam = 0",
            "ViSpamReviews": "spam = Label != 0 (subtype type_<SpamLabel>); toxic = 0",
            "ViSFD": "clean; toxic = 0, spam = 0",
            "ShopeeReviews/ShopeeReviewsUnaccented": "clean; toxic = 0, spam = 0",
            "AmazonReviews": "clean (class is sentiment, not spam); toxic = 0, spam = 0",
            "Jigsaw": "toxic = target >= 0.5 (subtype from 5 subtype cols >= 0.5); spam = 0",
            "Deysi": "spam = label == spam; toxic = 0",
            "SMSSpam": "spam = label == 1; toxic = 0",
            "ViSpamLLM": "LLM-generated, filtered; spam = label == spam; toxic = 0",
            "ViHamLLM": "LLM-generated, filtered; clean; toxic = 0, spam = 0",
            "FakeReviews": "Flowerly modern-fake-reviews (base) Amazon product reviews: label CG = fake review/spam (origin llm), OR = real review/clean (origin human); toxic = 0",
            "LLMBoth": "LLM-generated `both` (toxic = 1, spam = 1, origin llm), produced by generate_both_llm.ipynb; filtered by LLM heuristic filter",
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [f"# Unified dataset report ({MODE} mode)", ""]
    lines.append(f"- Mode: **{MODE}** (env `DATASET_MODE`)")
    lines.append(f"- Seed: {SEED}")
    lines.append(f"- Split target: **train {TRAIN_RATIO:.0%} / val {VAL_RATIO:.0%} / test {TEST_RATIO:.0%}** (final, after train-only augmentation)")
    lines.append(f"- Actual final split: train {outputs['train']:,} ({output_ratios['train']:.2%}) / "
                 f"val {outputs['val']:,} ({output_ratios['val']:.2%}) / "
                 f"test {outputs['test']:,} ({output_ratios['test']:.2%}); total {current_total:,}")
    if MODE == "balanced":
        lines.append(f"- Actual balanced class target: {class_target:,} each (limited by toxic_only); "
                     f"vi toxic_only prioritized slightly after augmentation "
                     f"(final vi share {EXTRA_STATS['vi_toxic_priority']['final_vi_share_in_toxic_only']:.1%})")
    lines.append(f"- Planned total after `both`: {planned_total:,}; remaining to {TARGET_TOTAL:,}: {remaining_to_target:,}")
    lines.append(f"- `LLMBoth` loaded: {EXTRA_STATS.get('llm_both_loaded', False)}; files: {EXTRA_STATS.get('llm_both_files', [])}")
    lines.append(f"- ViHSD toxic rows in train: {aug_stats.get('vihsd_toxic_before', 0) + aug_stats.get('vihsd_repeat_added', 0):,} "
                 f"(repeat={VIHSD_TOXIC_TRAIN_REPEAT}; added {aug_stats.get('vihsd_repeat_added', 0):,} copies of "
                 f"{aug_stats.get('vihsd_toxic_before', 0):,} original rows)")
    lines.append(f"- Unaccented augmentation (train only): {aug_stats.get('unaccented_added', 0):,} added rows "
                 f"({UNACCENTED_AUG_RATIO:.0%} of {aug_stats.get('vi_train_rows_before_unaccented', 0):,} vi rows; "
                 f"dropped {aug_stats.get('unaccented_dropped_duplicate_text', 0):,} duplicate text, "
                 f"{aug_stats.get('unaccented_dropped_val_test_leak', 0):,} val/test leak; aug=unaccented)")
    lines.append("")
    lines.append("## Final counts per split")
    lines.append("")
    lines.append("| Split | Rows | Share | clean | toxic_only | spam_only | vi | en |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, d in [("train", train_df), ("val", val_df), ("test", test_df)]:
        vc = d["class"].value_counts()
        lc = d["lang"].value_counts()
        lines.append(f"| {name} | {len(d):,} | {len(d) / max(1, current_total):.2%} | "
                     f"{vc.get('clean', 0):,} | {vc.get('toxic_only', 0):,} | {vc.get('spam_only', 0):,} | "
                     f"{lc.get('vi', 0):,} | {lc.get('en', 0):,} |")
    lines.append("")
    lines.append("## Current counts per (lang, class)")
    lines.append("")
    lines.append("| Lang | Class | train_base | train (final) | val | test | available pool | target |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for lang in ["vi", "en"]:
        for cls in ["clean", "toxic_only", "spam_only", "both"]:
            r = split_counts_report[(lang, cls)]
            lines.append(f"| {lang} | {cls} | {r['train_base']:,} | {r['train']:,} | {r['val']:,} | "
                         f"{r['test']:,} | {r['available']:,} | {r['target']:,} |")
    lines.append("")
    lines.append(f"- `clean`, `toxic_only`, `spam_only` each target **{class_target:,}** base rows (limited by toxic_only). "
                 f"After train-only augmentation, final toxic_only: vi {EXTRA_STATS['vi_toxic_priority']['final_vi_toxic_only']:,} "
                 f"vs en {EXTRA_STATS['vi_toxic_priority']['final_en_toxic_only']:,} "
                 f"(vi share {EXTRA_STATS['vi_toxic_priority']['final_vi_share_in_toxic_only']:.1%}; prioritized slightly).")
    lines.append("- clean/spam are split 50/50 vi/en where availability allows.")
    lines.append("- `both` target = 4,000 vi + 4,000 en from `both_dataset.csv` (source `LLMBoth`). If absent, `both` = 0.")
    lines.append("")
    lines.append("## VOZ cap")
    lines.append("")
    lines.append(f"- VOZ-HSD max share = {VOZ_MAX_SHARE:.0%} of vi toxic_only; VOZ rows kept: "
                 f"{EXTRA_STATS['voz_cap']['voz_kept']:,} / {EXTRA_STATS['voz_cap']['voz_vi_toxic_raw']:,} "
                 f"(dropped {EXTRA_STATS['voz_cap']['voz_dropped']:,}); non-VOZ vi toxic = {EXTRA_STATS['voz_cap']['non_voz_vi_toxic']:,}.")
    lines.append("- VOZ / non-VOZ vi toxic_only are split separately with the same per-split ratio so each split stays <= 50% VOZ.")
    lines.append("")
    lines.append("## LLM quality filter")
    lines.append("")
    lines.append("Rules: too short/few words, symbol-heavy, repeated chars >=5, repeated words, low unique-word ratio, spaced single letters, artifact 'chất vải', chat template markers.")
    for s, st in LLM_FILTER_STATS.items():
        lines.append(f"- {s}: kept {st['kept']:,} / {st['before']:,} (removed {st['removed']:,})")
    lines.append("")
    lines.append("## Source distribution in train")
    lines.append("")
    lines.append("| Source | Lang | Rows |")
    lines.append("|---|---|---:|")
    for src, cnt in train_df["source"].value_counts().items():
        lg = train_df.loc[train_df["source"] == src, "lang"].iloc[0]
        lines.append(f"| {src} | {lg} | {cnt:,} |")
    lines.append("")
    lines.append("## Source distribution in test")
    lines.append("")
    lines.append("| Source | Rows |")
    lines.append("|---|---:|")
    for src, cnt in test_df["source"].value_counts().items():
        lines.append(f"| {src} | {cnt:,} |")
    lines.append("")
    lines.append("## Cleaning / leakage checks")
    lines.append("")
    lines.append(f"- Raw rows: {raw_n:,}")
    lines.append(f"- Empty text dropped: {empty_dropped:,}")
    lines.append(f"- Exact duplicate rows removed: {dedup_removed:,}")
    lines.append(f"- Duplicate texts with conflicting labels: {conflict_count:,}")
    for k, v in leak_checks.items():
        lines.append(f"- {k}: {v}")
    for k, v in exact_overlap_checks.items():
        lines.append(f"- {k}: {v:,}")
    lines.append("")
    lines.append("## Split design")
    lines.append("")
    lines.append("- Group-disjoint stratified split: same near-duplicate group (accent-stripped text hash; Amazon grouped by reviewerID) always lands in one split.")
    lines.append("- Per-stratum split fraction is solved so that final train (including train-only ViHSD repeat + unaccented augmentation) is 80%, val 10%, test 10%.")
    lines.append("- Val/test never contain augmented rows; augmented texts are checked against val/test for exact overlap.")
    lines.append("- VITHSD overlaps VIHSD 10,000/10,001 rows; priority dedup keeps ViHSD labels.")
    lines.append("- `origin` marks weak (VOZ-HSD), synthetic (vne_dataset), llm (ViSpamLLM, ViHamLLM, FakeReviews CG fake reviews), unknown (Deysi), human (others incl. FakeReviews OR real reviews).")
    lines.append("")
    lines.append("## Label mapping")
    lines.append("")
    for k, v in manifest["label_mapping"].items():
        lines.append(f"- **{k}**: {v}")
    lines.append("")
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")

    print("== Done ==")
    print(json.dumps({
        "outputs": manifest["outputs"],
        "output_ratios": manifest["output_ratios"],
        "class_target": class_target,
        "vi_toxic_priority": EXTRA_STATS["vi_toxic_priority"],
        "split_class_counts": manifest["split_class_counts"],
        "leak_checks": leak_checks,
        "exact_overlap_checks": exact_overlap_checks,
        "unaccented_augmentation": manifest["unaccented_augmentation"],
        "remaining_to_target_after_both": remaining_to_target,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
