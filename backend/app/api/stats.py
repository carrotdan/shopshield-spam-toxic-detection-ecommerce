"""Dashboard statistics (docs/05 `/v1/stats/*`)."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.deps import Principal, get_principal

router = APIRouter(prefix="/v1/stats", tags=["stats"])

BEFORE_MODEL_LAYERS = ("l0_empty", "l1_memory", "l1_rules", "l1_5_dedup")

OVERVIEW_SQL = text(
    """
    SELECT
        count(*) AS decisions,
        count(*) FILTER (WHERE decision = 'HIDE' AND NOT shadow) AS auto_hidden,
        count(*) FILTER (WHERE decision = 'REVIEW') AS needs_review,
        count(*) FILTER (WHERE decision = 'APPROVE') AS approved,
        count(*) FILTER (WHERE layer <> 'l2_model') AS before_model,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS median_latency
    FROM decisions
    WHERE tenant_id = :tenant_id AND created_at >= :since
    """
)

PER_DAY_SQL = text(
    """
    SELECT to_char(date_trunc('day', created_at), 'YYYY-MM-DD') AS day,
           decision,
           count(*) AS count
    FROM decisions
    WHERE tenant_id = :tenant_id AND created_at >= :since
    GROUP BY 1, 2
    ORDER BY 1
    """
)

LAYERS_SQL = text(
    """
    SELECT layer, decision, count(*) AS count
    FROM decisions
    WHERE tenant_id = :tenant_id AND created_at >= :since
    GROUP BY layer, decision
    ORDER BY count DESC
    """
)

REASONS_SQL = text(
    """
    SELECT reason->>'code' AS code, count(*) AS count
    FROM decisions, jsonb_array_elements(COALESCE(reasons, '[]'::jsonb)) AS reason
    WHERE tenant_id = :tenant_id AND created_at >= :since
      AND reason->>'code' IS NOT NULL
    GROUP BY 1
    ORDER BY count DESC
    LIMIT 10
    """
)


def _since(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


@router.get("/overview")
def overview(
    days: int = Query(default=7, ge=1, le=90),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> dict:
    since = _since(days)
    row = db.execute(OVERVIEW_SQL, {"tenant_id": principal.tenant_id, "since": since}).one()
    total = row.decisions or 0
    per_day = [
        {"day": record.day, "decision": record.decision, "count": record.count}
        for record in db.execute(PER_DAY_SQL, {"tenant_id": principal.tenant_id, "since": since})
    ]
    reasons = [
        {"code": record.code, "count": record.count}
        for record in db.execute(REASONS_SQL, {"tenant_id": principal.tenant_id, "since": since})
    ]
    return {
        "days": days,
        "items": total,
        "auto_hidden": row.auto_hidden or 0,
        "needs_review": row.needs_review or 0,
        "approved": row.approved or 0,
        "median_latency_ms": round(float(row.median_latency), 1) if row.median_latency else None,
        "share_before_model": round((row.before_model or 0) / total, 4) if total else 0.0,
        "per_day": per_day,
        "top_reasons": reasons,
    }


@router.get("/layers")
def layers(
    days: int = Query(default=7, ge=1, le=90),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
) -> dict:
    since = _since(days)
    rows = list(db.execute(LAYERS_SQL, {"tenant_id": principal.tenant_id, "since": since}))
    total = sum(record.count for record in rows)
    before_model = sum(record.count for record in rows if record.layer in BEFORE_MODEL_LAYERS)
    return {
        "days": days,
        "items": total,
        "share_before_model": round(before_model / total, 4) if total else 0.0,
        "rows": [
            {"layer": record.layer, "decision": record.decision, "count": record.count}
            for record in rows
        ],
    }
