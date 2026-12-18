#!/usr/bin/env python3
"""Fetch clothing & accessories products from dummyjson.com and seed them into woo-demo.

Usage (from repo root or infra/woo-demo):
    python3 infra/woo-demo/seed_fashion_products.py --limit 30
"""

import argparse
import json
import subprocess
import urllib.request
from pathlib import Path

CATEGORIES = [
    ("mens-shirts", "Men's Shirts"),
    ("tops", "Tops"),
    ("womens-dresses", "Women's Dresses"),
    ("mens-shoes", "Men's Shoes"),
    ("womens-shoes", "Women's Shoes"),
    ("womens-bags", "Women's Bags"),
    ("sunglasses", "Sunglasses"),
    ("mens-watches", "Men's Watches"),
    ("womens-watches", "Women's Watches"),
    ("womens-jewellery", "Women's Jewellery"),
]

WOO_DEMO_DIR = Path(__file__).resolve().parent


def wp(*args: str) -> str:
    cmd = [
        "docker",
        "compose",
        "exec",
        "-T",
        "wpcli",
        "php",
        "-d",
        "memory_limit=1G",
        "/usr/local/bin/wp",
        "--path=/var/www/html",
        *args,
    ]
    res = subprocess.run(cmd, cwd=WOO_DEMO_DIR, check=True, text=True, capture_output=True)
    return res.stdout.strip()


def fetch_category(slug: str) -> list[dict]:
    url = f"https://dummyjson.com/products/category/{slug}?limit=10"
    req = urllib.request.Request(url, headers={"User-Agent": "ShopShield-Demo-Seeder/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("products", [])


def existing_skus() -> set[str]:
    raw = wp("wc", "product", "list", "--user=admin", "--fields=sku", "--format=json")
    rows = json.loads(raw or "[]")
    return {str(r["sku"]) for r in rows if r.get("sku")}


def ensure_categories() -> dict[str, int]:
    raw = wp("wc", "product_cat", "list", "--user=admin", "--fields=id,slug", "--format=json")
    cats = {r["slug"]: int(r["id"]) for r in json.loads(raw or "[]") if r.get("slug")}
    for slug, name in CATEGORIES:
        if slug in cats:
            continue
        out = wp(
            "wc",
            "product_cat",
            "create",
            "--user=admin",
            f"--name={name}",
            f"--slug={slug}",
            "--porcelain",
        )
        cats[slug] = int(out.splitlines()[-1].strip())
    return cats


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed fashion products into woo-demo")
    parser.add_argument("--limit", type=int, default=30, help="Max total products to seed")
    args = parser.parse_args()

    skus = existing_skus()
    cat_ids = ensure_categories()
    created = 0
    skipped = 0

    for slug, _ in CATEGORIES:
        if created >= args.limit:
            break
        products = fetch_category(slug)
        for item in products:
            if created >= args.limit:
                break
            sku = f"fashion-{item['id']}"
            if sku in skus:
                skipped += 1
                continue

            images = item.get("images") or []
            thumb = item.get("thumbnail")
            img_url = images[0] if images else thumb
            images_json = json.dumps([{"src": img_url}]) if img_url else "[]"
            cats_json = json.dumps([{"id": cat_ids[slug]}])

            try:
                wp(
                    "wc",
                    "product",
                    "create",
                    "--user=admin",
                    f"--name={item['title']}",
                    "--type=simple",
                    "--status=publish",
                    f"--sku={sku}",
                    f"--regular_price={item['price']}",
                    f"--description={item.get('description', '')}",
                    f"--categories={cats_json}",
                    f"--images={images_json}",
                    "--porcelain",
                )
                skus.add(sku)
                created += 1
                print(f"[{created}/{args.limit}] created: {item['title']} ({slug})")
            except subprocess.CalledProcessError as exc:
                print(f"warn: failed {item['title']}: {exc.stderr.strip()}")

    print(f"done: created={created}, skipped={skipped}")


if __name__ == "__main__":
    main()
