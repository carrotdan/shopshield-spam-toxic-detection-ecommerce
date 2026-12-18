"""WooCommerce REST adapter (docs/06 §WooCommerce adapter).

Only reads approved reviews and only ever sets `hold` (hide) or `approved` (restore).
"""

import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx

from app.core.errors import validation_error
from app.integrations.base import ActionResult, ChannelContext, IncomingItem, register

TIMEOUT_SECONDS = 10.0
PER_PAGE = 100
OVERLAP = timedelta(seconds=60)
PRODUCT_CACHE_SECONDS = 600
STATUS_MAP = {"hide": "hold", "restore": "approved"}


class WooCommerceAdapter:
    type = "woocommerce"
    supports_polling = True

    def __init__(self) -> None:
        self._product_cache: dict[tuple[str, str], tuple[float, str | None]] = {}

    # --- config ------------------------------------------------------------

    def validate_config(self, cfg: dict) -> None:
        base_url = str(cfg.get("base_url") or "").rstrip("/")
        key = str(cfg.get("consumer_key") or "")
        secret = str(cfg.get("consumer_secret") or "")
        if not base_url.startswith(("http://", "https://")):
            raise validation_error("config.base_url must start with http:// or https://")
        if not key.startswith("ck_"):
            raise validation_error("config.consumer_key must start with ck_")
        if not secret.startswith("cs_"):
            raise validation_error("config.consumer_secret must start with cs_")
        cfg["base_url"] = base_url
        cfg["consumer_key"] = key
        cfg["consumer_secret"] = secret

    def _client(self, cfg: dict) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=cfg["base_url"],
            auth=(cfg["consumer_key"], cfg["consumer_secret"]),
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        )

    @staticmethod
    def _api(path: str) -> str:
        return f"/wp-json/wc/v3/{path.lstrip('/')}"

    # --- connection --------------------------------------------------------

    async def test_connection(self, cfg: dict) -> ActionResult:
        self.validate_config(cfg)
        try:
            async with self._client(cfg) as client:
                response = await client.get(self._api("products/reviews"), params={"per_page": 1})
        except httpx.HTTPError as exc:
            return ActionResult(False, True, f"connection failed: {type(exc).__name__}")
        if response.status_code == 200:
            return ActionResult(True, False, "ok")
        if response.status_code in (401, 403):
            return ActionResult(False, False, f"authentication failed ({response.status_code})")
        return ActionResult(False, True, f"unexpected status {response.status_code}")

    # --- polling -----------------------------------------------------------

    async def fetch_new(self, channel: ChannelContext) -> tuple[list[IncomingItem], dict]:
        cfg = channel.config
        self.validate_config(cfg)
        after = (channel.poll_cursor or {}).get("after")
        items: list[IncomingItem] = []
        newest: datetime | None = None

        async with self._client(cfg) as client:
            page = 1
            while page <= 20:
                params = {
                    "status": "approved",
                    "dates_are_gmt": "true",
                    "orderby": "date_gmt",
                    "order": "asc",
                    "per_page": PER_PAGE,
                    "page": page,
                }
                if after:
                    params["after"] = after
                response = await client.get(self._api("products/reviews"), params=params)
                if response.status_code >= 500:
                    raise httpx.HTTPError(f"store error {response.status_code}")
                if response.status_code != 200:
                    raise httpx.HTTPStatusError(
                        "reviews request failed",
                        request=response.request,
                        response=response,
                    )
                batch = response.json()
                if not isinstance(batch, list) or not batch:
                    break
                for raw in batch:
                    item = self._to_item(raw)
                    if item is None:
                        continue
                    items.append(item)
                    stamp = item.created_at
                    if stamp and (newest is None or stamp > newest):
                        newest = stamp
                if len(batch) < PER_PAGE:
                    break
                page += 1

            names: dict[str, str | None] = {}
            for product_id in {item.product_id for item in items if item.product_id}:
                names[product_id] = await self.product_name(client, cfg["base_url"], product_id)
            items = [
                replace(item, product_name=names.get(item.product_id))
                if item.product_id and not item.product_name
                else item
                for item in items
            ]

        if newest is not None:
            cursor = {"after": (newest - OVERLAP).isoformat().replace("+00:00", "Z")}
        else:
            cursor = dict(channel.poll_cursor or {})
        return self._dedupe(items), cursor

    def _to_item(self, raw: dict) -> IncomingItem | None:
        try:
            external_id = str(raw["id"])
        except (KeyError, TypeError):
            return None
        created_at = _parse_dt(raw.get("date_created_gmt") or raw.get("date_created"))
        return IncomingItem(
            external_id=external_id,
            text=raw.get("review") or "",
            created_at=created_at,
            product_id=str(raw["product_id"]) if raw.get("product_id") else None,
            author_display=(raw.get("reviewer") or None),
            author_ref=(raw.get("reviewer_email") or None),
            rating=int(raw["rating"]) if raw.get("rating") not in (None, "", 0) else None,
        )

    async def product_name(
        self, client: httpx.AsyncClient, base_url: str, product_id: str
    ) -> str | None:
        key = (base_url, product_id)
        cached = self._product_cache.get(key)
        if cached and time.monotonic() - cached[0] < PRODUCT_CACHE_SECONDS:
            return cached[1]
        try:
            response = await client.get(
                self._api(f"products/{product_id}"), params={"_fields": "id,name"}
            )
        except httpx.HTTPError:
            return None
        name = response.json().get("name") if response.status_code == 200 else None
        self._product_cache[key] = (time.monotonic(), name)
        return name

    @staticmethod
    def _dedupe(items: list[IncomingItem]) -> list[IncomingItem]:
        seen: dict[str, IncomingItem] = {}
        for item in items:
            seen[item.external_id] = item
        return list(seen.values())

    # --- actions -----------------------------------------------------------

    async def hide(self, channel: ChannelContext, event) -> ActionResult:
        return await self._set_status(channel, event, "hide")

    async def restore(self, channel: ChannelContext, event) -> ActionResult:
        return await self._set_status(channel, event, "restore")

    async def _set_status(self, channel: ChannelContext, event, action: str) -> ActionResult:
        cfg = channel.config
        try:
            async with self._client(cfg) as client:
                response = await client.put(
                    self._api(f"products/reviews/{event.external_id}"),
                    json={"status": STATUS_MAP[action]},
                )
        except httpx.TimeoutException:
            return ActionResult(False, True, "timeout")
        except httpx.HTTPError as exc:
            return ActionResult(False, True, f"connection failed: {type(exc).__name__}")

        if 200 <= response.status_code < 300:
            return ActionResult(True, False, f"status set to {STATUS_MAP[action]}")
        if response.status_code in (401, 403, 404):
            return ActionResult(False, False, f"rejected ({response.status_code})")
        if response.status_code == 429 or response.status_code >= 500:
            return ActionResult(False, True, f"retryable ({response.status_code})")
        return ActionResult(False, False, f"failed ({response.status_code})")


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


register(WooCommerceAdapter())
