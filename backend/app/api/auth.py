from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import AppError, unauthorized
from app.core.ratelimit import FailureThrottle
from app.db.models import User
from app.db.session import get_db
from app.deps import Principal, get_principal

router = APIRouter(prefix="/v1/auth", tags=["auth"])

LOGIN_THROTTLE = FailureThrottle(limit=5, window_seconds=15 * 60)


EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class LoginBody(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    id: str
    email: str
    role: str
    tenant_id: str | None


def user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id),
        email=user.email,
        role=user.role,
        tenant_id=str(user.tenant_id) if user.tenant_id else None,
    )


@router.post("/login")
def login(body: LoginBody, request: Request, db: Session = Depends(get_db)) -> dict:
    client_ip = request.client.host if request.client else "unknown"
    throttle_key = f"{client_ip}|{body.email.lower()}"
    if LOGIN_THROTTLE.is_blocked(throttle_key):
        raise AppError(
            "rate_limited",
            "Too many failed logins, try again later",
            429,
            headers={"Retry-After": "900"},
        )

    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if (
        user is None
        or not user.is_active
        or not security.verify_password(body.password, user.password_hash)
    ):
        LOGIN_THROTTLE.record_failure(throttle_key)
        raise unauthorized("Invalid email or password")

    LOGIN_THROTTLE.reset(throttle_key)
    token = security.create_access_token(user.id, user.role, user.tenant_id)
    return {"access_token": token, "token_type": "bearer", "user": user_out(user).model_dump()}


@router.get("/me")
def me(principal: Principal = Depends(get_principal)) -> dict:
    return {
        "id": str(principal.user_id),
        "email": principal.email,
        "role": principal.role,
        "tenant_id": str(principal.tenant_id) if principal.tenant_id else None,
    }
