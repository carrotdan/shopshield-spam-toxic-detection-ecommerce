"""Send simulated reviews to the API (docs/06 §Simulator).

Run from `backend/`:
    python scripts/simulate.py --api http://localhost:8000 --key ssk_... \
        --csv ../data/demo_stream.csv --rate 20 --duration 60 [--spam-burst] \
        [--channel-id <simulator channel id>]

`--spam-burst` injects bursts (one author, near-identical texts) to exercise the burst layer.
Pass `--channel-id` (or `SHOPSHIELD_CHANNEL_ID`) with the simulator channel id: that channel
has no actions, so decisions only. Without it, events go to the generic_api channel.
"""

import argparse
import csv
import os
import random
import sys
import time
import uuid
from pathlib import Path

import httpx

FALLBACK = [
    ("Hang dung mo ta, giao nhanh, dong goi can than.", 5),
    ("Chat lieu tot, minh mua lan thu hai roi.", 5),
    ("San pham on, gia hop ly, se mua lai.", 4),
    ("Giao hang hoi cham nhung hang nguyen ven.", 3),
    ("Dung nhu quang cao, nhan vien tu van nhiet tinh.", 5),
    ("Ban hang gia re, lien he 0901234567 de dat hang.", 5),
    ("Mua ngay tai shopee.vn/giam-gia gia chi 50k.", 4),
    ("Ai can mua ib zalo 0987654321 nhe.", 3),
    ("Do ngu, ban hang nhu vay thi nghi luon.", 1),
    ("Oc cho that, khong bao gio mua lai.", 1),
]
BURST_TEXT = "Shop minh ban hang chinh hang, ai can inbox zalo 0901234567 nhe"


def load_texts(path: str | None) -> list[tuple[str, int]]:
    if path and Path(path).is_file():
        rows: list[tuple[str, int]] = []
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                text = (row.get("text") or "").strip()
                if not text:
                    continue
                try:
                    rating = int(float(row.get("rating") or 5))
                except ValueError:
                    rating = 5
                rows.append((text, rating))
        if rows:
            return rows
    return FALLBACK


def build_events(
    rng: random.Random,
    pool: list[tuple[str, int]],
    run_id: str,
    start: int,
    size: int,
    burst: bool,
    channel: str | None = None,
):
    events = []
    for offset in range(size):
        index = start + offset
        text, rating = rng.choice(pool)
        author = rng.randrange(40)
        if burst and index % 10 == 0:
            author = 999
            # Near-identical variants so the near-duplicate layer sees them, not the exact cache.
            text = BURST_TEXT + " " * (index % 3) + ("!" if index % 2 else ".")
        event = {
            "external_id": f"sim_{run_id}_{index}",
            "product": {"id": str(1 + index % 5), "name": f"San pham {1 + index % 5}"},
            "author": {"display_name": "Khach", "id": f"u_{author}"},
            "rating": rating,
            "text": text,
        }
        if channel:
            event["channel"] = channel
        events.append(event)
    return events


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--api",
        "--api-url",
        dest="api",
        default=os.environ.get("SHOPSHIELD_API_URL", "http://localhost:8000"),
    )
    parser.add_argument(
        "--key", "--api-key", dest="key", default=os.environ.get("SHOPSHIELD_API_KEY", "")
    )
    parser.add_argument("--csv", default=None)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument(
        "--rate", type=float, default=0.0, help="events per second; 0 = as fast as possible"
    )
    parser.add_argument("--duration", type=float, default=0.0, help="stop after this many seconds")
    parser.add_argument("--spam-burst", action="store_true")
    parser.add_argument(
        "--channel-id",
        default=os.environ.get("SHOPSHIELD_CHANNEL_ID") or None,
        help="channel UUID (use the simulator channel; default is the generic_api channel)",
    )
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    if not args.key:
        print("error: pass --key or set SHOPSHIELD_API_KEY", file=sys.stderr)
        sys.exit(2)

    rng = random.Random(args.seed)
    pool = load_texts(args.csv)
    run_id = uuid.uuid4().hex[:6]
    headers = {"Authorization": f"Bearer {args.key}"}
    started = time.monotonic()
    deadline = started + args.duration if args.duration else None
    sent = 0
    index = 0
    target_total = None if args.duration else args.count

    with httpx.Client(base_url=args.api, headers=headers, timeout=30) as client:
        while True:
            if deadline is not None and time.monotonic() >= deadline:
                break
            if target_total is not None and index >= target_total:
                break
            size = 100
            if target_total is not None:
                size = min(100, target_total - index)
            events = build_events(rng, pool, run_id, index, size, args.spam_burst, args.channel_id)
            response = client.post("/v1/events/batch", json={"events": events})
            response.raise_for_status()
            sent += len(response.json()["results"])
            index += size
            if args.rate > 0:
                expected = started + sent / args.rate
                wait = expected - time.monotonic()
                if wait > 0:
                    time.sleep(wait)

    elapsed = max(time.monotonic() - started, 1e-9)
    print(f"sent {sent} events in {elapsed:.2f}s ({sent / elapsed:.1f}/s)")


if __name__ == "__main__":
    main()
