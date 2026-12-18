from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.audit import write_audit
from app.api.auth import EMAIL_PATTERN
from app.core import security
from app.core.errors import conflict, not_found, validation_error
from app.db.models import User
from app.db.session import get_db
from app.deps import Principal, require_roles

router = APIRouter(prefix="/v1/users", tags=["users"])

MANAGED_ROLES = ("owner", "moderator")


class UserCreateBody(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=8, max_length=200)
    role: str = Field(pattern="^(owner|moderator)$")


class UserUpdateBody(BaseModel):
    role: str | None = Field(default=None, pattern="^(owner|moderator)$")
    password: str | None = Field(default=None, min_length=8, max_length=200)
    is_active: bool | None = None


def _user_out(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "role": user.role,
        "tenant_id": str(user.tenant_id) if user.tenant_id else None,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


def _own_user(db: Session, principal: Principal, user_id: UUID) -> User:
    user = db.scalar(select(User).where(User.id == user_id, User.tenant_id == principal.tenant_id))
    if user is None:
        raise not_found("User not found")
    return user


@router.get("")
def list_users(
    principal: Principal = Depends(require_roles("owner")), db: Session = Depends(get_db)
) -> dict:
    rows = db.scalars(
        select(User).where(User.tenant_id == principal.tenant_id).order_by(User.created_at)
    ).all()
    return {"items": [_user_out(row) for row in rows]}


@router.post("", status_code=201)
def create_user(
    body: UserCreateBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise conflict("A user with this email already exists")
    user = User(
        tenant_id=principal.tenant_id,
        email=email,
        password_hash=security.hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.flush()
    write_audit(
        db,
        action="user.create",
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        entity="user",
        entity_id=user.id,
        meta={"role": user.role},
    )
    db.commit()
    db.refresh(user)
    return _user_out(user)


@router.put("/{user_id}")
def update_user(
    user_id: UUID,
    body: UserUpdateBody,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> dict:
    user = _own_user(db, principal, user_id)
    changes: dict = {}
    if body.role is not None and body.role != user.role:
        user.role = body.role
        changes["role"] = body.role
    if body.password is not None:
        user.password_hash = security.hash_password(body.password)
        changes["password"] = "changed"
    if body.is_active is not None and body.is_active != user.is_active:
        if user.id == principal.user_id and not body.is_active:
            raise validation_error("You cannot deactivate your own account")
        user.is_active = body.is_active
        changes["is_active"] = body.is_active
    if changes:
        write_audit(
            db,
            action="user.update",
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            entity="user",
            entity_id=user.id,
            meta=changes,
        )
        db.commit()
    return _user_out(user)


@router.delete("/{user_id}", status_code=204)
def deactivate_user(
    user_id: UUID,
    response: Response,
    principal: Principal = Depends(require_roles("owner")),
    db: Session = Depends(get_db),
) -> Response:
    user = _own_user(db, principal, user_id)
    if user.id == principal.user_id:
        raise validation_error("You cannot deactivate your own account")
    if user.is_active:
        user.is_active = False
        write_audit(
            db,
            action="user.deactivate",
            user_id=principal.user_id,
            tenant_id=principal.tenant_id,
            entity="user",
            entity_id=user.id,
        )
        db.commit()
    return Response(status_code=204)
