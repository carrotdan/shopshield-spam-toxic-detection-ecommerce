"""Generic API channel: actions go to the tenant's outbound webhook (docs/06 §Generic API)."""

import hashlib
import hmac
import json
from datetime import UTC, datetime

import httpx

from app.core.errors import validation_error
from app.integrations.base import ActionResult, ChannelContext, register

TIMEOUT_SECONDS = 10.0


class GenericApiAdapter:
    type = "generic_api"
    supports_polling = False

    def validate_config(self, cfg: dict) -> None:
        url = str(cfg.get("webhook_url") or "")
        if url and not url.startswith(("http://", "https://")):
            raise validation_error("config.webhook_url must start with http:// or https://")
        secret = str(cfg.get("webhook_secret") or "")
        if url and not secret:
            raise validation_error("config.webhook_secret is required with a webhook")
        cfg["webhook_url"] = url
        cfg["webhook_secret"] = secret

    async def test_connection(self, cfg: dict) -> ActionResult:
        self.validate_config(cfg)
        url = cfg.get("webhook_url")
        if not url:
            return ActionResult(True, False, "no webhook configured (ingestion only)")
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = await client.get(url)
        except httpx.HTTPError as exc:
            return ActionResult(False, True, f"connection failed: {type(exc).__name__}")
        if response.status_code < 500:
            return ActionResult(True, False, f"reachable ({response.status_code})")
        return ActionResult(False, True, f"retryable ({response.status_code})")

    async def fetch_new(self, channel: ChannelContext):
        raise NotImplementedError("generic_api channels are fed through POST /v1/events")

    async def hide(self, channel: ChannelContext, event) -> ActionResult:
        return await self._notify(channel, event, "hide")

    async def restore(self, channel: ChannelContext, event) -> ActionResult:
        return await self._notify(channel, event, "restore")

    async def _notify(self, channel: ChannelContext, event, action: str) -> ActionResult:
        cfg = channel.config
        url = cfg.get("webhook_url")
        if not url:
            return ActionResult(False, False, "channel has no webhook_url")
        body = json.dumps(
            {
                "event_id": str(event.id),
                "external_id": event.external_id,
                "action": action,
                "decided_at": datetime.now(UTC).isoformat(),
            },
            separators=(",", ":"),
        ).encode()
        signature = hmac.new(
            str(cfg.get("webhook_secret", "")).encode(), body, hashlib.sha256
        ).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-ShopShield-Signature": f"sha256={signature}",
        }
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=False) as client:
                response = await client.post(url, content=body, headers=headers)
        except httpx.TimeoutException:
            return ActionResult(False, True, "timeout")
        except httpx.HTTPError as exc:
            return ActionResult(False, True, f"connection failed: {type(exc).__name__}")

        if 200 <= response.status_code < 300:
            return ActionResult(True, False, f"webhook {response.status_code}")
        if response.status_code in (408, 429) or response.status_code >= 500:
            return ActionResult(False, True, f"retryable ({response.status_code})")
        return ActionResult(False, False, f"rejected ({response.status_code})")


register(GenericApiAdapter())
