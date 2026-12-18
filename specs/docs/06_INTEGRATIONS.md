# 06 — Integrations

## Adapter interface (`integrations/base.py`)
```python
@dataclass class IncomingItem: external_id:str; product_id:str|None; product_name:str|None; author_display:str|None
                               author_ref:str|None; rating:int|None; text:str; created_at:datetime
@dataclass class ActionResult: ok:bool; retryable:bool; detail:str
class ChannelAdapter(Protocol):
    type: str
    def validate_config(self, cfg: dict) -> None
    async def test_connection(self, cfg) -> ActionResult
    async def fetch_new(self, channel) -> tuple[list[IncomingItem], dict]   # items, new_cursor ; polling adapters only
    async def hide(self, channel, event) -> ActionResult
    async def restore(self, channel, event) -> ActionResult
```
Registry maps `type` → adapter. The core never imports a concrete adapter outside the registry. Adding a platform = one new file.

## Poller (`integrations/poller.py`, runs in the worker)
Every `POLL_INTERVAL_SECONDS`, for each channel with `status=active` whose adapter supports `fetch_new`:
1. `fetch_new` with the channel cursor → items, new cursor. Insert events `INSERT ... ON CONFLICT (tenant_id, channel_id, external_id) DO NOTHING`, computing `author_key = HMAC_SHA256(tenant_salt, lower(author_ref or author_display))`, `text_hash`, `norm_hash` at insert time.
2. Save the cursor and `last_polled_at` only after the insert committed. On errors set `last_error`; after 5 consecutive failures set `status=error`.
Channel creation sets the initial cursor to **now** (no backfill) unless `backfill_days` (0–30, default 0) is given.

## WooCommerce adapter (verified against the Woo REST docs: `developer.woocommerce.com/docs/apis/rest-api/v3/product-reviews/`)
Config (encrypted): `base_url` (e.g. `http://localhost:8080`), `consumer_key`, `consumer_secret`.
- **Fetch**: `GET {base}/wp-json/wc/v3/products/reviews?status=approved&after=<cursor_iso>&dates_are_gmt=true&orderby=date_gmt&order=asc&per_page=100&page=N` until a page returns <100 items. The `after` cursor = max `date_created_gmt` seen **minus 60 s overlap** (dedupe is by the unique constraint). Reviews are returned as **HTML** (`<p>..</p>`): strip before use (`clean_text_v1` does it).
  Map: `external_id=str(id)`, `product_id=str(product_id)`, `author_display=reviewer`, `author_ref=reviewer_email` (hashed immediately, **never stored**), `rating`, `text=review`, `created_at=date_created_gmt`.
  Product name: `GET /wp-json/wc/v3/products/{id}?_fields=id,name` with an in-memory TTL cache (10 min).
- **Hide**: `PUT /wp-json/wc/v3/products/reviews/{external_id}` body `{"status":"hold"}` (hold = not publicly visible). **Restore**: `{"status":"approved"}`. Never use `trash` or `DELETE`. Treat 404 as non-retryable failure; 5xx/timeouts as retryable. Timeout 10 s.
- **Auth**: HTTP basic with consumer key/secret over HTTPS (as in Woo docs). **Spike required in M4**: verify auth on the local Docker store (plain HTTP). If basic auth is rejected on HTTP, put the store behind a local HTTPS reverse proxy (caddy `tls internal`) or, for local dev only, use the documented query-string key/secret fallback — record the choice in `docs/DECISIONS.md`.
- `test_connection`: `GET .../products/reviews?per_page=1` → ok if 200.
- Limits: if a shop's moderator manually changes a review's status in Woo admin, we do not sync it back (out of scope; mention in README).

## Demo store (`infra/woo-demo/`)
`docker-compose.yml` with services `db` (mariadb:11), `wordpress` (wordpress:php8.2-apache, port 8080), `wpcli` (wordpress:cli).
`setup.sh` (idempotent, uses wp-cli): `wp core install --url=http://localhost:8080 --title=DemoShop --admin_user=admin --admin_password=<env> --admin_email=...`; `wp plugin install woocommerce --activate`; `wp rewrite structure '/%postname%/' --hard` (**pretty permalinks are required for `/wp-json/` routes**); create 5 sample products with `wp wc product create --user=admin ...`; make sure reviews are enabled and guest reviews allowed.
REST keys: create once in the Woo admin UI — *WooCommerce → Settings → Advanced → REST API → Add key (Read/Write)* — then paste into the ShopShield channel form. Document these click-steps in `infra/woo-demo/README.md`. (Do not hack the DB to create keys.)
`scripts/woo_seed_reviews.py --base-url ... --key ... --secret ... --csv data/demo_stream.csv --rate 5 --count 200`: posts reviews **into Woo** (as shoppers would, via `POST /products/reviews`, `status=approved`) from a CSV built from the **test split** (never training data). This produces the end-to-end demo: review appears → worker hides it → hidden on the storefront.

## Generic API channel (P1)
For any platform: it calls `POST /v1/events`; for actions we call the tenant's **outbound webhook** (`config.webhook_url`, `config.webhook_secret`): `POST {event_id, external_id, action:"hide"|"restore", decided_at}` with header `X-ShopShield-Signature: sha256=<hmac(body, secret)>`; 2xx = done; retry as outbox. This is how a custom-built shop (or a future Haravan/Sapo/Shopify app) integrates without us writing a plugin.

## Simulator (`scripts/simulate.py`)
`python scripts/simulate.py --api http://localhost:8000 --key ssk_... --csv data/demo_stream.csv --rate 20 --duration 60 [--spam-burst]` posts events from a test-split CSV at a fixed rate; with `--spam-burst` injects bursts (same author, near-identical texts) to exercise L1.5. Channel type `simulator` has no actions (decisions only).

## Actions executor (`integrations/actions.py`)
Claims due `actions` rows (`FOR UPDATE SKIP LOCKED`), calls the adapter, on success sets `actions.status=done`, `events.visibility` (`hidden` after hide, `visible` after restore). Backoff 30 s, 2 min, 10 min, 1 h, 6 h then `failed`. Before executing a `hide`, re-read `overrides`: if a `keep` override appeared meanwhile, cancel the action.
Dashboard shows a banner when any action is `failed` for the tenant.

## SSRF guard
When `ALLOW_PRIVATE_URLS=false`, reject channel/webhook URLs that resolve to loopback, link-local, or private ranges; only `http/https`.
