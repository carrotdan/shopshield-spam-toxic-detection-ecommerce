import secrets

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.api.auth import EMAIL_PATTERN
from app.core import security
from app.core.errors import conflict
from app.db.models import Tenant, User
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.moderation.policy import new_tenant_policy

router = APIRouter(prefix="/v1/tenants", tags=["tenants"])


class TenantCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9-]*$")
    owner_email: str = Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)
    owner_password: str = Field(min_length=8, max_length=200)
    retention_days: int = Field(default=90, ge=1, le=3650)


def _tenant_out(tenant: Tenant) -> dict:
    return {
        "id": str(tenant.id),
        "name": tenant.name,
        "slug": tenant.slug,
        "policy_version": tenant.policy_version,
        "retention_days": tenant.retention_days,
        "created_at": tenant.created_at.isoformat(),
    }


@router.get("")
def list_tenants(
    principal: Principal = Depends(require_roles("admin")), db: Session = Depends(get_db)
) -> dict:
    rows = db.scalars(select(Tenant).order_by(Tenant.created_at)).all()
    return {"items": [_tenant_out(row) for row in rows]}


@router.post("", status_code=201)
def create_tenant(
    body: TenantCreateBody,
    principal: Principal = Depends(require_roles("admin")),
    db: Session = Depends(get_db),
) -> dict:
    if db.scalar(select(Tenant).where(Tenant.slug == body.slug)) is not None:
        raise conflict("A tenant with this slug already exists")
    email = body.owner_email.lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise conflict("A user with this email already exists")

    tenant = Tenant(
        name=body.name,
        slug=body.slug,
        tenant_salt=secrets.token_hex(32),
        retention_days=body.retention_days,
        policy=new_tenant_policy(),
    )
    db.add(tenant)
    db.flush()
    owner = User(
        tenant_id=tenant.id,
        email=email,
        password_hash=security.hash_password(body.owner_password),
        role="owner",
    )
    db.add(owner)
    db.flush()
    write_audit(
        db,
        action="tenant.create",
        user_id=principal.user_id,
        tenant_id=tenant.id,
        entity="tenant",
        entity_id=tenant.id,
        meta={"slug": tenant.slug, "owner_id": str(owner.id)},
    )
    db.commit()
    db.refresh(tenant)
    return {**_tenant_out(tenant), "owner": {"id": str(owner.id), "email": owner.email}}
