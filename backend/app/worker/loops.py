"""Worker loops (docs/02). M2 runs `pipeline_loop` and `retention_loop`."""

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.db.models import AuditItem, AuditJob, Tenant
from app.integrations.actions import run_actions
from app.integrations.poller import poll_channels
from app.ml.backend import ModelBackend
from app.moderation.pipeline import preview, process_batch
from app.worker.claim import claim_jobs

logger = logging.getLogger("shopshield.worker")

IDLE_SLEEP_SECONDS = 0.2
JOBS_SLEEP_SECONDS = 0.5
ACTIONS_SLEEP_SECONDS = 1.0
POLLER_SLEEP_SECONDS = 5.0
RETENTION_INTERVAL_SECONDS = 24 * 60 * 60

RETENTION_SQL = text(
    """
    UPDATE events SET text = NULL
    FROM tenants
    WHERE events.tenant_id = tenants.id
      AND events.text IS NOT NULL
      AND events.received_at < now() - (tenants.retention_days || ' days')::interval
    """
)

AUDIT_ITEMS_SQL = text(
    """
    DELETE FROM audit_items USING audit_jobs, tenants
    WHERE audit_items.job_id = audit_jobs.id
      AND audit_jobs.tenant_id = tenants.id
      AND audit_jobs.created_at < now() - (tenants.retention_days || ' days')::interval
    """
)


async def _sleep_or_stop(stop: asyncio.Event, seconds: float) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
    except TimeoutError:
        pass


async def pipeline_loop(
    stop: asyncio.Event,
    backend: ModelBackend | None,
    worker_id: str,
    session_factory: sessionmaker,
) -> None:
    while not stop.is_set():
        try:
            processed = await asyncio.to_thread(
                process_batch, session_factory, backend, worker_id, settings.BATCH_SIZE
            )
        except Exception as exc:  # keep the loop alive
            logger.warning("pipeline batch failed: %s", type(exc).__name__)
            processed = 0
        if processed >= settings.BATCH_SIZE:
            continue
        await _sleep_or_stop(stop, IDLE_SLEEP_SECONDS)


async def poller_loop(stop: asyncio.Event, session_factory: sessionmaker) -> None:
    while not stop.is_set():
        try:
            inserted = await poll_channels(session_factory)
            if inserted:
                logger.info("poller inserted %s events", inserted)
        except Exception as exc:
            logger.warning("poller pass failed: %s", type(exc).__name__)
        await _sleep_or_stop(stop, float(settings.POLL_INTERVAL_SECONDS))


async def actions_loop(stop: asyncio.Event, session_factory: sessionmaker) -> None:
    while not stop.is_set():
        try:
            await run_actions(session_factory)
        except Exception as exc:
            logger.warning("actions pass failed: %s", type(exc).__name__)
        await _sleep_or_stop(stop, ACTIONS_SLEEP_SECONDS)


MANUAL_SECONDS_PER_ITEM = 10
SUMMARY_TOP_FLAGGED = 20
AUDIT_PROGRESS_EVERY = 50


def _audit_summary(items: list[AuditItem]) -> dict:
    """Counts, the top flagged rows and the time-saved estimate (docs/07 §Audit)."""
    by_decision: dict[str, int] = {}
    by_layer: dict[str, int] = {}
    by_label: dict[str, int] = {}
    flagged = []
    for item in items:
        decision = item.decision or "APPROVE"
        by_decision[decision] = by_decision.get(decision, 0) + 1
        by_layer[item.layer or "unknown"] = by_layer.get(item.layer or "unknown", 0) + 1
        for label in item.labels or []:
            by_label[label] = by_label.get(label, 0) + 1
        if decision in ("REVIEW", "HIDE"):
            flagged.append(item)

    flagged.sort(
        key=lambda row: (
            row.decision == "HIDE",
            max(row.p_toxic or 0.0, row.p_spam or 0.0),
            -row.row_idx,
        ),
        reverse=True,
    )
    auto_resolved = by_decision.get("APPROVE", 0) + by_decision.get("HIDE", 0)
    return {
        "total": len(items),
        "by_decision": by_decision,
        "by_label": by_label,
        "by_layer": by_layer,
        "auto_resolved": auto_resolved,
        "manual_seconds_per_item": MANUAL_SECONDS_PER_ITEM,
        "time_saved_seconds": auto_resolved * MANUAL_SECONDS_PER_ITEM,
        "top_flagged": [
            {
                "row_idx": row.row_idx,
                "text": (row.text or "")[:500],
                "rating": row.rating,
                "decision": row.decision,
                "labels": row.labels or [],
                "p_toxic": row.p_toxic,
                "p_spam": row.p_spam,
                "layer": row.layer,
                "reasons": [reason.get("code") for reason in (row.reasons or [])],
            }
            for row in flagged[:SUMMARY_TOP_FLAGGED]
        ],
    }


def process_jobs(
    backend: ModelBackend | None, session_factory: sessionmaker, limit: int = 4
) -> int:
    """Run queued job rows through the shared pipeline, with no events, actions or memory writes."""
    processed = 0
    for kind in ("dryrun", "audit"):
        with session_factory() as db:
            jobs = claim_jobs(db, kind, limit)
        for job in jobs:
            with session_factory() as db:
                job = db.get(AuditJob, job.id)
                if job is None:
                    continue
                tenant = db.get(Tenant, job.tenant_id)
                items = db.scalars(
                    select(AuditItem).where(AuditItem.job_id == job.id).order_by(AuditItem.row_idx)
                ).all()
                try:
                    for index, item in enumerate(items, start=1):
                        trace = preview(db, backend, tenant.id, item.text or "", item.rating)
                        item.decision = trace["decision"]
                        item.labels = trace["labels"]
                        item.p_toxic = trace["p_toxic"]
                        item.p_spam = trace["p_spam"]
                        item.layer = trace["layer"]
                        item.reasons = trace["reasons"]
                        item.trace = trace
                        job.processed = index
                        if kind == "audit" and index % AUDIT_PROGRESS_EVERY == 0:
                            db.commit()
                    if kind == "audit":
                        job.summary = _audit_summary(items)
                    job.status = "done"
                    job.finished_at = datetime.now(UTC)
                    db.commit()
                    processed += 1
                except Exception as exc:
                    db.rollback()
                    job = db.get(AuditJob, job.id)
                    if job is not None:
                        job.status = "failed"
                        job.finished_at = datetime.now(UTC)
                        job.summary = {"error": type(exc).__name__}
                        db.commit()
                    logger.warning(
                        "%s job %s failed: %s", kind, job.id if job else "?", type(exc).__name__
                    )
    return processed


def process_dry_runs(
    backend: ModelBackend | None, session_factory: sessionmaker, limit: int = 4
) -> int:
    """Run queued jobs of both kinds; kept as the worker entry point for the jobs loop."""
    return process_jobs(backend, session_factory, limit)


async def jobs_loop(
    stop: asyncio.Event, backend: ModelBackend | None, session_factory: sessionmaker
) -> None:
    while not stop.is_set():
        try:
            await asyncio.to_thread(process_jobs, backend, session_factory)
        except Exception as exc:
            logger.warning("jobs loop failed: %s", type(exc).__name__)
        await _sleep_or_stop(stop, JOBS_SLEEP_SECONDS)


def run_retention(session_factory: sessionmaker) -> int:
    """Null review text past the tenant window and drop old audit items (docs/05)."""
    with session_factory() as db:
        cleared = db.execute(RETENTION_SQL).rowcount or 0
        db.execute(AUDIT_ITEMS_SQL)
        db.commit()
    return cleared


async def retention_loop(stop: asyncio.Event, session_factory: sessionmaker) -> None:
    while not stop.is_set():
        try:
            cleared = await asyncio.to_thread(run_retention, session_factory)
            if cleared:
                logger.info("retention cleared text for %s events", cleared)
        except Exception as exc:
            logger.warning("retention loop failed: %s", type(exc).__name__)
        await _sleep_or_stop(stop, RETENTION_INTERVAL_SECONDS)
