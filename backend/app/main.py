import logging

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api import (
    api_keys,
    audit,
    auth,
    channels,
    events,
    policy,
    queue,
    rules,
    stats,
    system,
    tenants,
    users,
)
from app.config import settings
from app.core.errors import register_error_handlers
from app.core.logging import RequestIdMiddleware, configure_logging
from app.db.session import SessionLocal

configure_logging()
logger = logging.getLogger("shopshield")

app = FastAPI(title="ShopShield AI", version="0.1.0")
app.add_middleware(RequestIdMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

health_router = APIRouter()


@health_router.get("/health", response_model=None)
def health() -> dict | JSONResponse:
    """Liveness plus database check. Returns 503 when the DB is unreachable (docs/05)."""
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.warning("health check: database unreachable")
        return JSONResponse({"status": "error", "db": False}, status_code=503)
    return {"status": "ok", "db": True}


app.include_router(health_router)
for module in (
    auth,
    audit,
    events,
    api_keys,
    users,
    tenants,
    policy,
    rules,
    channels,
    system,
    queue,
    stats,
):
    app.include_router(module.router)
