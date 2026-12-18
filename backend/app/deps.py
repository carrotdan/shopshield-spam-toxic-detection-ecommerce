from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import forbidden, unauthorized
from app.db.models import ApiKey, User
from app.db.session import get_db

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    role: str
    tenant_id: UUID | None
    email: str


@dataclass(frozen=True)
class ApiKeyPrincipal:
    api_key_id: UUID
    tenant_id: UUID


def get_principal(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> Principal:
    if creds is None:
        raise unauthorized()
    try:
        claims = security.decode_access_token(creds.credentials)
    except jwt.PyJWTError:
        raise unauthorized("Invalid or expired token") from None

    try:
        user_id = UUID(claims["sub"])
    except (KeyError, ValueError):
        raise unauthorized("Invalid token subject") from None

    user = db.get(User, user_id)
    if user is None or not user.is_active or user.role != claims.get("role"):
        raise unauthorized("Invalid or expired token")
    tenant_id = UUID(claims["tenant_id"]) if claims.get("tenant_id") else None
    if tenant_id != user.tenant_id:
        raise unauthorized("Invalid or expired token")
    return Principal(user_id=user.id, role=user.role, tenant_id=user.tenant_id, email=user.email)


def require_roles(*roles: str):
    """Dependency factory: the caller must hold one of `roles` (docs/05 role matrix)."""

    def _check(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in roles:
            raise forbidden()
        return principal

    return _check


def get_api_key_principal(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> ApiKeyPrincipal:
    if creds is None:
        raise unauthorized()
    parts = security.split_api_key(creds.credentials)
    if parts is None:
        raise unauthorized("Invalid API key")
    prefix, secret = parts
    row = db.scalar(select(ApiKey).where(ApiKey.key_prefix == prefix))
    if row is None or row.revoked_at is not None:
        raise unauthorized("Invalid API key")
    if not security.api_key_matches(secret, row.key_hash):
        raise unauthorized("Invalid API key")
    db.execute(update(ApiKey).where(ApiKey.id == row.id).values(last_used_at=datetime.now(UTC)))
    db.commit()
    return ApiKeyPrincipal(api_key_id=row.id, tenant_id=row.tenant_id)
