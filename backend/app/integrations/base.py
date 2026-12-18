"""Adapter contract and registry (docs/06 §Adapter interface)."""

import ipaddress
import json
import socket
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import urlparse

from app.config import settings
from app.core import security
from app.core.errors import validation_error


@dataclass(frozen=True)
class IncomingItem:
    external_id: str
    text: str
    created_at: datetime | None = None
    product_id: str | None = None
    product_name: str | None = None
    author_display: str | None = None
    author_ref: str | None = None
    rating: int | None = None


@dataclass(frozen=True)
class ActionResult:
    ok: bool
    retryable: bool = False
    detail: str = ""


@dataclass(frozen=True)
class ChannelContext:
    id: object
    tenant_id: object
    type: str
    name: str
    config: dict
    poll_cursor: dict | None = None


class ChannelAdapter(Protocol):
    type: str

    def validate_config(self, cfg: dict) -> None: ...

    async def test_connection(self, cfg: dict) -> ActionResult: ...

    async def fetch_new(self, channel: ChannelContext) -> tuple[list[IncomingItem], dict]: ...

    async def hide(self, channel: ChannelContext, event) -> ActionResult: ...

    async def restore(self, channel: ChannelContext, event) -> ActionResult: ...


_REGISTRY: dict[str, ChannelAdapter] = {}


def register(adapter: ChannelAdapter) -> ChannelAdapter:
    _REGISTRY[adapter.type] = adapter
    return adapter


def get_adapter(channel_type: str) -> ChannelAdapter:
    adapter = _REGISTRY.get(channel_type)
    if adapter is None:
        raise validation_error(f"unsupported channel type '{channel_type}'")
    return adapter


def channel_types() -> list[str]:
    return sorted(_REGISTRY)


def has_polling(channel_type: str) -> bool:
    adapter = _REGISTRY.get(channel_type)
    return bool(adapter and getattr(adapter, "supports_polling", False))


def load_config(channel) -> dict:
    """Decrypt a channel's stored JSON config."""
    if not channel.config_enc:
        return {}
    return json.loads(security.decrypt_json(channel.config_enc))


def channel_context(channel) -> ChannelContext:
    return ChannelContext(
        id=channel.id,
        tenant_id=channel.tenant_id,
        type=channel.type,
        name=channel.name,
        config=load_config(channel),
        poll_cursor=channel.poll_cursor,
    )


# --- SSRF guard (docs/06 §SSRF guard) --------------------------------------


def check_url_allowed(url: str) -> None:
    """Only http/https; reject private targets when ALLOW_PRIVATE_URLS is false."""
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise validation_error("URL must be http(s) with a host")
    if settings.ALLOW_PRIVATE_URLS:
        return
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parsed.hostname, None)}
    except OSError:
        raise validation_error("URL host cannot be resolved") from None
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise validation_error("URL resolves to a private address")


# Importing the concrete adapters registers them.
from app.integrations import generic_api, simulator, woocommerce  # noqa: E402,F401
