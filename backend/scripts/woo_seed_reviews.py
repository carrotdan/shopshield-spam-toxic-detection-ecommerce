"""Post demo reviews into the WooCommerce store (docs/06 §Demo store).

Run from `backend/`:
    python scripts/woo_seed_reviews.py --base-url http://localhost:8080 \
        --key ck_... --secret cs_... --rate 5 --count 20

Reviews are posted through `POST /wp-json/wc/v3/products/reviews` with `status=approved`, the
same way a shopper's review lands, so the poller can pick them up. Text comes from the test
split (`../data/test.csv`) when present, else from a small built-in sample.
"""

import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path

import httpx

FALLBACK_TEXTS = [
    "Hang dung mo ta, giao nhanh.",
    "Chat luong tot, se mua lai.",
    "San pham ok, dong goi can than.",
    "Giao hang hoi cham nhung hang nguyen ven.",
    "Dung nhu quang cao, gia hop ly.",
    "Mua ngay gia re, lien he 0901234567.",
    "Ban hang lua dao, goi 0912345678 de biet.",
    "Ai can mua ib zalo 0987654321.",
    "Do ngu, ban hang kieu nay thi nghi.",
    "Oc cho that, khong bao gio mua lai.",
]


def load_texts(path: str | None, count: int) -> list[str]:
    texts: list[str] = []
    if path and Path(path).is_file():
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                text = (row.get("text") or "").strip()
                if text:
                    texts.append(text)
    if not texts:
        texts = list(FALLBACK_TEXTS)
    random.shuffle(texts)
    while len(texts) < count:
        texts.extend(texts[: count - len(texts)])
    return texts[:count]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8080")
    parser.add_argument("--key", required=True)
    parser.add_argument("--secret", required=True)
    parser.add_argument("--csv", default="../data/test.csv")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--rate", type=float, default=5.0, help="reviews per second")
    parser.add_argument("--product-ids", default="", help="comma separated; default: auto")
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    auth = (args.key, args.secret)
    with httpx.Client(base_url=base, auth=auth, timeout=20) as client:
        if args.product_ids:
            product_ids = [pid.strip() for pid in args.product_ids.split(",") if pid.strip()]
        else:
            response = client.get(
                "/wp-json/wc/v3/products", params={"per_page": 20, "_fields": "id"}
            )
            response.raise_for_status()
            product_ids = [str(item["id"]) for item in response.json()]
        if not product_ids:
            print("error: the store has no products", file=sys.stderr)
            sys.exit(2)

        texts = load_texts(args.csv, args.count)
        delay = 1.0 / args.rate if args.rate > 0 else 0.0
        posted = 0
        for index, text in enumerate(texts):
            payload = {
                "product_id": int(random.choice(product_ids)),
                "review": text,
                "reviewer": f"Shopper {index + 1}",
                "reviewer_email": f"shopper{index + 1}@example.com",
                "rating": random.choice([1, 2, 3, 4, 5]),
                "status": "approved",
            }
            response = client.post("/wp-json/wc/v3/products/reviews", json=payload)
            if response.status_code >= 400:
                print(f"error {response.status_code}: {response.text[:200]}", file=sys.stderr)
                break
            posted += 1
            if delay:
                time.sleep(delay)
        print(json.dumps({"posted": posted, "store": base}))


if __name__ == "__main__":
    main()
