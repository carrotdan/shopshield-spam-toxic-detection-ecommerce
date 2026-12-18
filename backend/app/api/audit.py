"""Audit-log writes and CSV audit jobs (docs/05).

`write_audit` records admin changes; the `/v1/audit` routes scan an uploaded CSV through the
same pipeline layers and never create events, actions or memory rows.
"""

import csv
import io
from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.db.models import AuditItem, AuditJob, AuditLog
from app.db.session import get_db
from app.deps import Principal, require_roles

router = APIRouter(prefix="/v1/audit", tags=["audit"])


def write_audit(
    db: Session,
    *,
    action: str,
    user_id=None,
    tenant_id=None,
    entity: str | None = None,
    entity_id=None,
    meta: dict | None = None,
) -> None:
    """Append one `audit_log` row. Never pass review text, emails or secrets in `meta`."""
    db.add(
        AuditLog(
            tenant_id=tenant_id,
            user_id=user_id,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id is not None else None,
            meta=meta,
        )
    )


MAX_ROWS = 20_000
MAX_BYTES = 10 * 1024 * 1024
REQUIRED_COLUMNS = ("text",)
OPTIONAL_COLUMNS = ("rating", "author", "product")
DOWNLOAD_COLUMNS = ("row_idx", "text", "rating", "decision", "labels", "p_toxic", "p_spam", "layer")


def _job_out(job: AuditJob) -> dict:
    return {
        "id": str(job.id),
        "kind": job.kind,
        "filename": job.filename,
        "status": job.status,
        "total": job.total,
        "processed": job.processed,
        "summary": job.summary,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


def _rating(value: str) -> int | None:
    if value is None or value == "":
        return None
    try:
        rating = int(value)
    except ValueError:
        return None
    return rating if 1 <= rating <= 5 else None


def parse_csv(payload: bytes) -> list[dict]:
    """Validate the uploaded CSV and return the rows to audit. Raises `AppError` on bad input."""
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AppError("validation_error", "The CSV must be UTF-8 encoded", 400) from None

    try:
        reader = csv.DictReader(io.StringIO(text))
        fieldnames = [name.strip().lower() for name in (reader.fieldnames or [])]
        if not fieldnames or "text" not in fieldnames:
            raise AppError("validation_error", "The CSV needs a `text` column", 400)
        reader.fieldnames = fieldnames
        rows: list[dict] = []
        for raw in reader:
            if len(rows) >= MAX_ROWS:
                raise AppError(
                    "validation_error",
                    f"The CSV has more than {MAX_ROWS} rows",
                    400,
                    {"max_rows": MAX_ROWS},
                )
            body = (raw.get("text") or "").strip()
            if not body:
                continue
            rows.append({"text": body, "rating": _rating(raw.get("rating"))})
    except csv.Error as exc:
        raise AppError("validation_error", f"The CSV is not readable: {exc}", 400) from exc

    if not rows:
        raise AppError("validation_error", "The CSV has no rows with text", 400)
    return rows


@router.post("", status_code=202)
async def upload_audit(
    file: UploadFile = File(...),
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    if principal.tenant_id is None:
        raise AppError("forbidden", "A tenant is required", 403)

    payload = await file.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise AppError(
            "validation_error",
            "The CSV is larger than 10 MB",
            413,
            {"max_bytes": MAX_BYTES},
        )
    rows = parse_csv(payload)

    filename = (file.filename or "upload.csv")[:255]
    job = AuditJob(
        tenant_id=principal.tenant_id,
        user_id=principal.user_id,
        kind="audit",
        filename=filename,
        status="queued",
        total=len(rows),
    )
    db.add(job)
    db.flush()
    db.bulk_save_objects(
        [
            AuditItem(job_id=job.id, row_idx=index, text=row["text"], rating=row["rating"])
            for index, row in enumerate(rows)
        ]
    )
    db.commit()
    db.refresh(job)
    return _job_out(job)


@router.get("/{job_id}")
def get_audit(
    job_id: UUID,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> dict:
    job = db.scalar(
        select(AuditJob).where(
            AuditJob.id == job_id,
            AuditJob.tenant_id == principal.tenant_id,
            AuditJob.kind == "audit",
        )
    )
    if job is None:
        raise not_found("Audit job not found")
    return _job_out(job)


@router.get("/{job_id}/download")
def download_audit(
    job_id: UUID,
    principal: Principal = Depends(require_roles("owner", "moderator")),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    job = db.scalar(
        select(AuditJob).where(
            AuditJob.id == job_id,
            AuditJob.tenant_id == principal.tenant_id,
            AuditJob.kind == "audit",
        )
    )
    if job is None:
        raise not_found("Audit job not found")
    if job.status != "done":
        raise AppError("conflict", "The audit job is not finished", 409)

    items = db.scalars(
        select(AuditItem).where(AuditItem.job_id == job.id).order_by(AuditItem.row_idx)
    ).all()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(DOWNLOAD_COLUMNS)
    for item in items:
        writer.writerow(
            [
                item.row_idx,
                item.text or "",
                item.rating if item.rating is not None else "",
                item.decision or "",
                "|".join(item.labels or []),
                f"{item.p_toxic:.4f}" if item.p_toxic is not None else "",
                f"{item.p_spam:.4f}" if item.p_spam is not None else "",
                item.layer or "",
            ]
        )
    buffer.seek(0)
    headers = {"Content-Disposition": f'attachment; filename="audit_{job.id}.csv"'}
    return StreamingResponse(iter([buffer.getvalue()]), media_type="text/csv", headers=headers)
