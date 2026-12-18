# WooCommerce demo store

A self-hosted store for the end-to-end demo: a review lands in WooCommerce, the ShopShield
worker hides spam within about 30 s (poll interval + processing), and the review stays in the
store with status `hold` (nothing is deleted).

## Start the store

```bash
cd infra/woo-demo
docker compose up -d
bash setup.sh            # idempotent: WordPress, WooCommerce, pretty permalinks, 5 products
```

- Storefront: <http://localhost:8080>
- Admin: <http://localhost:8080/wp-admin> (user `admin`, password `demo-admin-password`)

`setup.sh` installs WordPress, activates WooCommerce, sets pretty permalinks
(`/%postname%/`, required for `/wp-json/`), enables reviews for guests, and creates 5 products.
WordPress CLI needs more PHP memory than the image default, so the script calls it with
`php -d memory_limit=1G /usr/local/bin/wp`.

## Create the REST API keys (click path)

1. Log in at <http://localhost:8080/wp-admin>.
2. Go to **WooCommerce → Settings → Advanced → REST API**.
3. Click **Add key**.
4. Description: `ShopShield`. User: `admin`. Permissions: **Read/Write**.
5. Click **Generate API key** and copy the **Consumer key** (`ck_...`) and
   **Consumer secret** (`cs_...`). The secret is shown once.

These two values go into the ShopShield channel form (Channels → New channel → WooCommerce),
or into `scripts/woo_seed_reviews.py --key ... --secret ...`. They are stored encrypted
(Fernet) and never returned by the API.

## Run the demo

1. In ShopShield: create a `woocommerce` channel with `base_url=http://localhost:8080`,
   the consumer key and the secret. Click **Test** — it must answer `ok`.
2. Start the worker: `cd backend && python -m app.worker`.
3. Post demo reviews into the store:

   ```bash
   cd backend
   python scripts/woo_seed_reviews.py --base-url http://localhost:8080 \
       --key ck_... --secret cs_... --rate 5 --count 20
   ```

4. Watch the result: spam reviews disappear from the storefront, appear as `hold` in
   **WooCommerce → Products → Reviews**, and show `hidden` in ShopShield's database
   (`select visibility from events where external_id = '<review id>'`).

## Notes and limits

- **Local HTTP and Basic auth:** tested in M4 — the Apache/PHP image passes the
  `Authorization` header, so Basic auth works over plain HTTP (see `docs/DECISIONS.md`).
  Do not expose this store to the internet.
- **Manual status changes are not synced back.** If a moderator changes a review's status in
  Woo admin, ShopShield does not notice (out of scope for this project).
- The store uses `hold`, never `trash` or `DELETE`. Restoring sets `approved`.
- Ports: 8080 (store). The ShopShield stack uses 8000 (API), 5173 (dashboard), 5432 (Postgres).
