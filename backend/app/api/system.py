"""System endpoints: model status and the dry-run job (docs/05).

The API must not import torch (docs/02), so model status is read from `model_meta.json` and
the model directory, not from a loaded model.
"""

import time
from pathlib import Path

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.errors import AppError
from app.db.models import Action, AuditItem, AuditJob, Event, Tenant
from app.db.session import get_db
from app.deps import Principal, require_roles
from app.ml.meta import ModelLoadError, load_meta
from app.moderation.policy import merge_policy

router = APIRouter(tags=["system"])

WEIGHT_SUFFIXES = (".safetensors", ".bin")
DRY_RUN_WAIT_SECONDS = 8.0
DRY_RUN_POLL_SECONDS = 0.1


def model_status(tenant_policy: dict | None = None) -> dict:
    model_dir = Path(settings.MODEL_DIR)
    policy = merge_policy(tenant_policy)
    payload = {
        "backend": settings.MODEL_BACKEND,
        "version": None,
        "device": settings.MODEL_DEVICE,
        "status": "degraded",
        "thresholds": {
            label: {"review": policy[label]["review"], "hide": policy[label]["hide"]}
            for label in ("toxic", "spam")
        },
        "max_length": 256,
        "reason": None,
    }
    if not model_dir.is_dir():
        payload["reason"] = "MODEL_DIR not found"
        return payload
    try:
        meta = load_meta(model_dir)
    except ModelLoadError as exc:
        payload["reason"] = str(exc)
        return payload

    has_config = (model_dir / "config.json").is_file()
    has_weights = any(path.suffix in WEIGHT_SUFFIXES for path in model_dir.iterdir())
    payload.update(
        {
            "version": meta.version,
            "max_length": meta.max_length,
            "thresholds": meta.thresholds
            or {
                label: {"review": policy[label]["review"], "hide": policy[label]["hide"]}
                for label in ("toxic", "spam")
            },
        }
    )
    if not has_config or not has_weights:
        payload["reason"] = "model files are incomplete"
        return payload
    payload["status"] = "ok"
    return payload


@router.get("/v1/system/model")
def system_model(
    principal: Principal = Depends(require_roles("admin", "owner")),
    db: Session = Depends(get_db),
) -> dict:
    tenant = db.get(Tenant, principal.tenant_id) if principal.tenant_id is not None else None
    payload = model_status(tenant.policy if tenant is not None else None)
    queue_depth = 0
    failed_actions = 0
    if principal.tenant_id is not None:
        queue_depth = db.scalar(
            select(func.count())
            .select_from(Event)
            .where(
                Event.tenant_id == principal.tenant_id, Event.status.in_(("queued", "processing"))
            )
        )
        failed_actions = db.scalar(
            select(func.count())
            .select_from(Action)
            .where(Action.tenant_id == principal.tenant_id, Action.status == "failed")
        )
    payload["queue_depth"] = queue_depth or 0
    payload["failed_actions"] = failed_actions or 0
    return payload


class DryRunBody(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    rating: int | None = Field(default=None, ge=1, le=5)


@router.post("/v1/dry-run")
def dry_run(
    body: DryRunBody,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    if principal.tenant_id is None:
        raise AppError("forbidden", "A tenant is required", 403)
    tenant = db.get(Tenant, principal.tenant_id)
    if tenant is None:
        raise AppError("not_found", "Tenant not found", 404)

    job = AuditJob(
        tenant_id=tenant.id,
        user_id=principal.user_id,
        kind="dryrun",
        status="queued",
        total=1,
    )
    db.add(job)
    db.flush()
    db.add(AuditItem(job_id=job.id, row_idx=0, text=body.text, rating=body.rating))
    db.commit()
    job_id = job.id

    deadline = time.monotonic() + DRY_RUN_WAIT_SECONDS
    while time.monotonic() < deadline:
        db.expire_all()
        current = db.get(AuditJob, job_id)
        if current is not None and current.status in ("done", "failed"):
            item = db.scalar(
                select(AuditItem).where(AuditItem.job_id == job_id).order_by(AuditItem.row_idx)
            )
            if current.status == "failed" or item is None or item.decision is None:
                raise AppError("internal_error", "Dry-run failed", 500)
            return {
                "job_id": str(job_id),
                "trace": item.trace or {},
                "decision": item.decision,
                "labels": item.labels or [],
                "layer": item.layer,
                "p_toxic": item.p_toxic,
                "p_spam": item.p_spam,
                "reasons": item.reasons or [],
            }
        time.sleep(DRY_RUN_POLL_SECONDS)

    raise AppError(
        "worker_busy",
        "The worker did not answer within 8 seconds",
        504,
        {"job_id": str(job_id)},
    )
