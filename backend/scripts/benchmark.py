"""Measure model throughput and latency (docs/09 §Performance benchmarks).

Run from `backend/`:
    python scripts/benchmark.py --csv ../data/test.csv --batch 16,32 --device auto

Prints texts/s, tokens/s and p50/p95/p99 latency per batch for dynamic padding on (one call per
batch) and off (one text per call). Report the measured numbers; never tune code to fake them.
"""

import argparse
import csv
import platform
import statistics
import sys
import time

from app.config import settings
from app.ml.backend import get_backend
from app.moderation.normalize import clean_text_v1


def read_texts(path: str, limit: int | None) -> list[str]:
    texts: list[str] = []
    with open(path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            text = clean_text_v1(row.get("text") or "")
            if text:
                texts.append(text)
            if limit and len(texts) >= limit:
                break
    return texts


def percentiles(values: list[float]) -> tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0

    def pick(fraction: float) -> float:
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
        return ordered[index]

    return statistics.median(values), pick(0.95), pick(0.99)


def count_tokens(backend, texts: list[str]) -> int:
    counter = getattr(backend, "count_tokens", None)
    if counter is not None:
        return counter(texts)
    return sum(len(text.split()) for text in texts)


def run_pass(backend, texts: list[str], batch_size: int) -> dict:
    latencies: list[float] = []
    tokens = 0
    started = time.perf_counter()
    for start in range(0, len(texts), batch_size):
        chunk = texts[start : start + batch_size]
        at = time.perf_counter()
        backend.predict(chunk)
        latencies.append((time.perf_counter() - at) * 1000)
        tokens += count_tokens(backend, chunk)
    total = time.perf_counter() - started
    p50, p95, p99 = percentiles(latencies)
    return {
        "texts": len(texts),
        "batches": len(latencies),
        "seconds": round(total, 3),
        "texts_per_second": round(len(texts) / total, 1) if total else 0.0,
        "tokens_per_second": round(tokens / total, 1) if total else 0.0,
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "p99_ms": round(p99, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True)
    parser.add_argument("--batch", default="16,32")
    parser.add_argument("--device", default=settings.MODEL_DEVICE)
    parser.add_argument("--limit", type=int, default=512)
    args = parser.parse_args()

    backend = get_backend()
    if backend is None:
        reason = "MODEL_BACKEND=dummy" if settings.MODEL_BACKEND == "dummy" else "model not loaded"
        print(f"error: no model backend ({reason})", file=sys.stderr)
        sys.exit(2)

    texts = read_texts(args.csv, args.limit)
    if not texts:
        print("error: no texts in the csv", file=sys.stderr)
        sys.exit(2)

    print(f"backend={backend.name} version={backend.version} device={backend.device}")
    print(f"machine={platform.platform()} python={platform.python_version()}")
    print(f"texts={len(texts)} infer_subbatch={settings.INFER_SUBBATCH}")
    print()
    header = (
        f"{'batch':>6} {'mode':>8} {'texts/s':>9} {'tokens/s':>10} "
        f"{'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8}"
    )
    print(header)
    for batch_size in [int(item) for item in args.batch.split(",") if item]:
        for mode, sub_batch in (("dynamic", batch_size), ("one-by-one", 1)):
            settings.INFER_SUBBATCH = sub_batch
            result = run_pass(backend, texts, batch_size)
            print(
                f"{batch_size:>6} {mode:>8} {result['texts_per_second']:>9} "
                f"{result['tokens_per_second']:>10} {result['p50_ms']:>8} "
                f"{result['p95_ms']:>8} {result['p99_ms']:>8}"
            )

    try:
        import torch

        if torch.cuda.is_available():
            allocated = torch.cuda.max_memory_allocated() / (1024**2)
            print(f"\nGPU: {torch.cuda.get_device_name(0)}, peak memory {allocated:.0f} MiB")
        else:
            print("\nGPU: none (CPU run)")
    except ImportError:
        pass


if __name__ == "__main__":
    main()
