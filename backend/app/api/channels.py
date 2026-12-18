import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.core import security
from app.core.errors import conflict, not_found, validation_error
from app.db.models import Channel, Event
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.integrations.base import check_url_allowed, get_adapter, load_config

router = APIRouter(prefix="/v1/channels", tags=["channels"])


class ChannelBody(BaseModel):
    type: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    config: dict[str, Any] = Field(default_factory=dict)
    backfill_days: int = Field(default=0, ge=0, le=30)


class ChannelUpdateBody(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    config: dict[str, Any] | None = None
    status: str | None = Field(default=None, pattern="^(active|paused|error)$")


def _out(channel: Channel) -> dict:
    return {
        "id": str(channel.id),
        "type": channel.type,
        "name": channel.name,
        "status": channel.status,
        "poll_cursor": channel.poll_cursor,
        "last_polled_at": channel.last_polled_at.isoformat() if channel.last_polled_at else None,
        "last_error": channel.last_error,
        "has_secret": bool(channel.config_enc),
        "created_at": channel.created_at.isoformat(),
    }


def _validate_config(channel_type: str, config: dict) -> dict:
    adapter = get_adapter(channel_type)
    cfg = dict(config)
    adapter.validate_config(cfg)
    for key in ("base_url", "webhook_url"):
        if cfg.get(key):
            check_url_allowed(cfg[key])
    return cfg


def _encrypt(config: dict) -> bytes:
    return security.encrypt_json(json.dumps(config))


def _own_channel(db: Session, principal: Principal, channel_id: UUID) -> Channel:
    channel = db.scalar(
        select(Channel).where(Channel.id == channel_id, Channel.tenant_id == principal.tenant_id)
    )
    if channel is None:
        raise not_found("Channel not found")
    return channel


@router.get("")
def list_channels(
    principal: Principal = Depends(require_roles("owner")), db: Session = Depends(get_db)
) -> dict:
    rows = db.scalars(
        select(Channel).where(Channel.tenant_id == principal.tenant_id).order_by(Channel.created_at)
    ).all()
    return {"items": [_out(row) for row in rows]}


@router.post("", status_code=201)
def create_channel(
    body: ChannelBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    config = _validate_config(body.type, body.config)
    now = datetime.now(UTC)
    cursor = {
        "after": (now - timedelta(days=body.backfill_days)).isoformat().replace("+00:00", "Z")
    }
    channel = Channel(
        tenant_id=principal.tenant_id,
        type=body.type,
        name=body.name,
        config_enc=_encrypt(config),
        status="active",
        poll_cursor=cursor,
    )
    db.add(channel)
    db.flush()
    write_audit(
        db,
        action="channel.create",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="channel",
        entity_id=channel.id,
        meta={"type": channel.type, "name": channel.name},
    )
    db.commit()
    db.refresh(channel)
    return _out(channel)


@router.put("/{channel_id}")
def update_channel(
    channel_id: UUID,
    body: ChannelUpdateBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    channel = _own_channel(db, principal, channel_id)
    changed: dict = {}
    if body.name is not None and body.name != channel.name:
        channel.name = body.name
        changed["name"] = body.name
    if body.status is not None and body.status != channel.status:
        channel.status = body.status
        changed["status"] = body.status
    if body.config is not None:
        current = load_config(channel)
        merged = {**current, **body.config}
        config = _validate_config(channel.type, merged)
        channel.config_enc = _encrypt(config)
        changed["config"] = "updated"
    if changed:
        write_audit(
            db,
            action="channel.update",
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            entity="channel",
            entity_id=channel.id,
            meta=changed,
        )
        db.commit()
        db.refresh(channel)
    return _out(channel)


@router.delete("/{channel_id}", status_code=204)
def delete_channel(
    channel_id: UUID,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> Response:
    channel = _own_channel(db, principal, channel_id)
    events = db.scalar(
        select(func.count()).select_from(Event).where(Event.channel_id == channel.id)
    )
    if events:
        raise conflict("Channel has events; pause it instead of deleting")
    write_audit(
        db,
        action="channel.delete",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="channel",
        entity_id=channel.id,
        meta={"type": channel.type},
    )
    db.delete(channel)
    db.commit()
    return Response(status_code=204)


@router.post("/{channel_id}/test")
async def test_channel(
    channel_id: UUID,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    channel = _own_channel(db, principal, channel_id)
    if not channel.config_enc:
        raise validation_error("Channel has no configuration")
    adapter = get_adapter(channel.type)
    config = load_config(channel)
    result = await adapter.test_connection(config)
    return {"ok": result.ok, "detail": result.detail}
