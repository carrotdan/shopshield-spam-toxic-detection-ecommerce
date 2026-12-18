from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.core import security
from app.core.errors import not_found
from app.db.models import ApiKey
from app.db.session import get_db
from app.deps import Principal, require_roles

router = APIRouter(prefix="/v1/api-keys", tags=["api-keys"])


class ApiKeyBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)


def _key_out(row: ApiKey) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "key_prefix": row.key_prefix,
        "created_at": row.created_at.isoformat(),
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
    }


@router.get("")
def list_keys(
    principal: Principal = Depends(require_roles("owner")), db: Session = Depends(get_db)
) -> dict:
    rows = db.scalars(
        select(ApiKey)
        .where(ApiKey.tenant_id == principal.tenant_id)
        .order_by(ApiKey.created_at.desc())
    ).all()
    return {"items": [_key_out(row) for row in rows]}


@router.post("", status_code=201)
def create_key(
    body: ApiKeyBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    full_key, prefix, key_digest = security.generate_api_key()
    row = ApiKey(
        tenant_id=principal.tenant_id, name=body.name, key_prefix=prefix, key_hash=key_digest
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        action="api_key.create",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="api_key",
        entity_id=row.id,
        meta={"name": row.name, "key_prefix": row.key_prefix},
    )
    db.commit()
    db.refresh(row)
    return {**_key_out(row), "api_key": full_key}


@router.delete("/{key_id}", status_code=204)
def revoke_key(
    key_id: UUID,
    response: Response,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> Response:
    row = db.scalar(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.tenant_id == principal.tenant_id)
    )
    if row is None:
        raise not_found("API key not found")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        write_audit(
            db,
            action="api_key.revoke",
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            entity="api_key",
            entity_id=row.id,
            meta={"key_prefix": row.key_prefix},
        )
        db.commit()
    response.status_code = 204
    return Response(status_code=204)
