"""Async load test for ShopShield ingest + worker end-to-end latency (docs/09).

Usage (from `backend/`):
    python scripts/loadtest.py --api http://localhost:8000 --key ssk_... \
        --channel-id <simulator_channel_id> --rate 20,50,100 --duration 30 \
        --csv ../data/test_v1.csv --out ../reports
"""

import argparse
import asyncio
import csv
import platform
import random
import statistics
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import text

from app.db.session import SessionLocal

FALLBACK_TEXTS = [
    ("Hang dung mo ta, giao nhanh, dong goi can than.", 5),
    ("Chat lieu tot, minh mua lan thu hai roi.", 5),
    ("San pham on, gia hop ly, se mua lai.", 4),
    ("Giao hang hoi cham nhung hang nguyen ven.", 3),
    ("Ban hang gia re, lien he 0901234567 de dat hang.", 5),
    ("Mua ngay tai shopee.vn/giam-gia gia chi 50k.", 4),
    ("Ai can mua ib zalo 0987654321 nhe.", 3),
    ("Do ngu, ban hang nhu vay thi nghi luon.", 1),
]


def load_pool(csv_path: str | None, limit: int = 2000) -> list[tuple[str, int]]:
    if csv_path and Path(csv_path).is_file():
        rows: list[tuple[str, int]] = []
        with open(csv_path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                body = (row.get("text") or "").strip()
                if not body:
                    continue
                try:
                    rating = int(float(row.get("rating") or 5))
                except ValueError:
                    rating = 5
                rows.append((body[:500], max(1, min(5, rating))))
                if len(rows) >= limit:
                    break
        if rows:
            return rows
    return FALLBACK_TEXTS


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 1)


def count_backlog(prefix: str) -> tuple[int, int]:
    with SessionLocal() as db:
        backlog = db.execute(
            text(
                "SELECT count(*) FROM events "
                "WHERE external_id LIKE :prefix AND status IN ('queued', 'processing')"
            ),
            {"prefix": f"{prefix}%"},
        ).scalar_one()
        done = db.execute(
            text(
                "SELECT count(*) FROM events "
                "WHERE external_id LIKE :prefix AND status IN ('done', 'error')"
            ),
            {"prefix": f"{prefix}%"},
        ).scalar_one()
    return int(backlog), int(done)


def read_e2e_latencies(prefix: str) -> tuple[list[float], int]:
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT EXTRACT(EPOCH FROM (d.created_at - e.received_at)) * 1000.0 AS ms "
                "FROM decisions d JOIN events e ON d.event_id = e.id "
                "WHERE e.external_id LIKE :prefix"
            ),
            {"prefix": f"{prefix}%"},
        ).fetchall()
        err_count = db.execute(
            text("SELECT count(*) FROM events WHERE external_id LIKE :prefix AND status = 'error'"),
            {"prefix": f"{prefix}%"},
        ).scalar_one()
    return [max(0.0, float(row[0])) for row in rows], int(err_count)


async def run_stage(
    api_url: str,
    api_key: str,
    channel_id: str | None,
    pool: list[tuple[str, int]],
    rate: int,
    duration: int,
    drain_timeout: int,
) -> dict:
    run_id = uuid.uuid4().hex[:8]
    prefix = f"lt_{run_id}_"
    rng = random.Random(42 + rate)
    total_target = rate * duration

    ingest_ms: list[float] = []
    accepted = 0
    rate_limited = 0
    errors = 0
    max_backlog = 0
    stop_monitor = asyncio.Event()

    async def monitor_backlog() -> None:
        nonlocal max_backlog
        while not stop_monitor.is_set():
            backlog, _ = await asyncio.to_thread(count_backlog, prefix)
            if backlog > max_backlog:
                max_backlog = backlog
            await asyncio.sleep(0.5)

    headers = {"Authorization": f"Bearer {api_key}"}
    limits = httpx.Limits(max_connections=max(50, rate * 2), max_keepalive_connections=50)

    async with httpx.AsyncClient(base_url=api_url, timeout=15.0, limits=limits) as client:
        monitor_task = asyncio.create_task(monitor_backlog())
        sem = asyncio.Semaphore(max(32, rate * 2))

        async def send_one(idx: int) -> None:
            nonlocal accepted, rate_limited, errors
            body_text, rating = rng.choice(pool)
            payload: dict = {
                "external_id": f"{prefix}{idx}",
                "product": {"id": str(1 + idx % 10), "name": f"Fashion item {1 + idx % 10}"},
                "author": {"display_name": "LoadUser", "id": f"lu_{idx % 50}"},
                "rating": rating,
                "text": body_text,
            }
            if channel_id:
                payload["channel"] = channel_id
            async with sem:
                t0 = time.perf_counter()
                try:
                    resp = await client.post("/v1/events", json=payload, headers=headers)
                    elapsed = (time.perf_counter() - t0) * 1000.0
                    ingest_ms.append(elapsed)
                    if resp.status_code in (200, 202):
                        accepted += 1
                    elif resp.status_code == 429:
                        rate_limited += 1
                    else:
                        errors += 1
                except httpx.HTTPError:
                    errors += 1

        started = time.perf_counter()
        tasks: list[asyncio.Task] = []
        interval = 1.0 / rate
        for idx in range(total_target):
            target_t = started + idx * interval
            now = time.perf_counter()
            if target_t > now:
                await asyncio.sleep(target_t - now)
            tasks.append(asyncio.create_task(send_one(idx)))

        await asyncio.gather(*tasks)
        send_elapsed = time.perf_counter() - started

        # Wait for the worker to drain all accepted events.
        drain_start = time.perf_counter()
        while time.perf_counter() - drain_start < drain_timeout:
            backlog, done = await asyncio.to_thread(count_backlog, prefix)
            if backlog > max_backlog:
                max_backlog = backlog
            if done >= accepted and backlog == 0:
                break
            await asyncio.sleep(0.5)
        total_elapsed = time.perf_counter() - started

        stop_monitor.set()
        await monitor_task

    e2e_ms, worker_errors = await asyncio.to_thread(read_e2e_latencies, prefix)
    sustained_eps = round(len(e2e_ms) / max(total_elapsed, 0.001), 1)

    return {
        "rate": rate,
        "duration_s": duration,
        "send_elapsed_s": round(send_elapsed, 2),
        "total_elapsed_s": round(total_elapsed, 2),
        "sent": total_target,
        "accepted": accepted,
        "processed": len(e2e_ms),
        "rate_limited": rate_limited,
        "errors": errors + worker_errors,
        "max_backlog": max_backlog,
        "sustained_eps": sustained_eps,
        "ingest_p50_ms": percentile(ingest_ms, 50),
        "ingest_p95_ms": percentile(ingest_ms, 95),
        "ingest_p99_ms": percentile(ingest_ms, 99),
        "e2e_p50_ms": percentile(e2e_ms, 50),
        "e2e_p95_ms": percentile(e2e_ms, 95),
        "e2e_p99_ms": percentile(e2e_ms, 99),
        "ingest_mean_ms": round(statistics.mean(ingest_ms), 1) if ingest_ms else 0.0,
        "e2e_mean_ms": round(statistics.mean(e2e_ms), 1) if e2e_ms else 0.0,
    }


def hardware_summary() -> str:
    parts = [f"{platform.platform()} (Python {platform.python_version()})"]
    try:
        import torch

        if torch.cuda.is_available():
            parts.append(f"GPU: {torch.cuda.get_device_name(0)}")
        else:
            parts.append("GPU: none (CPU)")
    except ImportError:
        pass
    return " | ".join(parts)


def render_markdown(results: list[dict], api_url: str, csv_path: str | None) -> str:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    lines = [
        f"# Load Test Report ({today})",
        "",
        f"- **API target**: `{api_url}`",
        f"- **Input dataset**: `{csv_path or 'built-in fallback pool'}`",
        f"- **Environment**: {hardware_summary()}",
        "",
        "## Results by offered rate",
        "",
        "| Rate (req/s) | Sent | Accepted | Processed | 429 | Errors | Max backlog | "
        "Sustained (ev/s) | Ingest p50/p95/p99 (ms) | E2E p50/p95/p99 (ms) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in results:
        ingest_str = f"{r['ingest_p50_ms']} / {r['ingest_p95_ms']} / {r['ingest_p99_ms']}"
        e2e_str = f"{r['e2e_p50_ms']} / {r['e2e_p95_ms']} / {r['e2e_p99_ms']}"
        lines.append(
            f"| {r['rate']} | {r['sent']} | {r['accepted']} | {r['processed']} | "
            f"{r['rate_limited']} | {r['errors']} | {r['max_backlog']} | {r['sustained_eps']} | "
            f"{ingest_str} | {e2e_str} |"
        )
    lines.extend(
        [
            "",
            "## Targets (docs/04)",
            "",
            "- Worker end-to-end (`decisions.created_at - events.received_at`) at 20 events/s: "
            "target `p95 <= 3000 ms`.",
            "- In-memory token-bucket ingestion rate limit per API key: `100 req/s` (`burst 200`).",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="ShopShield async load test")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--key", required=True, help="Tenant API key (ssk_...)")
    parser.add_argument("--channel-id", default=None, help="Simulator channel UUID")
    parser.add_argument("--rate", default="20,50,100", help="Comma-separated rates (req/s)")
    parser.add_argument("--duration", type=int, default=20, help="Seconds per rate stage")
    parser.add_argument("--drain-timeout", type=int, default=90, help="Max seconds to wait drain")
    parser.add_argument("--csv", default="../data/test_v1.csv")
    parser.add_argument("--out", default="../reports")
    args = parser.parse_args()

    pool = load_pool(args.csv)
    rates = [int(item.strip()) for item in args.rate.split(",") if item.strip()]
    results = []
    for rate in rates:
        print(f"running stage rate={rate} req/s duration={args.duration}s ...")
        res = asyncio.run(
            run_stage(
                args.api,
                args.key,
                args.channel_id,
                pool,
                rate,
                args.duration,
                args.drain_timeout,
            )
        )
        print(
            f"  accepted={res['accepted']}/{res['sent']} processed={res['processed']} "
            f"429={res['rate_limited']} err={res['errors']} max_backlog={res['max_backlog']} "
            f"ingest_p95={res['ingest_p95_ms']}ms e2e_p95={res['e2e_p95_ms']}ms "
            f"sustained={res['sustained_eps']} ev/s"
        )
        results.append(res)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    report_path = out_dir / f"loadtest_{today}.md"
    report_path.write_text(render_markdown(results, args.api, args.csv), encoding="utf-8")
    print(f"wrote {report_path}")


if __name__ == "__main__":
    main()
