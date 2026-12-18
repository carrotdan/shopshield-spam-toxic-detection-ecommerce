"""Export moderator feedback as a data-pipeline-v2 CSV (M8).

Schema: `text,y_toxic,y_spam,quality,source,neg_legit`.
Labels come from the moderator when human labels were given; otherwise a `hide`/`confirm`
uses the decision labels and a `keep`/`restore` means both 0. One row per reviewed event.

Usage:
    python scripts/export_feedback.py --out data/feedback_export.csv [--tenant <uuid>]
"""

import argparse
import csv
import sys
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Decision, Event, Feedback
from app.db.session import SessionLocal

COLUMNS = ["text", "y_toxic", "y_spam", "quality", "source", "neg_legit"]
SOURCE = "ShopShield"
NEGATIVE_ACTIONS = ("keep", "restore")


def _labels(feedback: Feedback, decision: Decision | None) -> tuple[int, int, str]:
    """Map one feedback row to `(y_toxic, y_spam, quality)`."""
    if feedback.human_toxic is not None or feedback.human_spam is not None:
        return int(bool(feedback.human_toxic)), int(bool(feedback.human_spam)), "human"
    if feedback.action in NEGATIVE_ACTIONS:
        return 0, 0, "gold"
    labels = list(decision.labels or []) if decision is not None else []
    return int("toxic" in labels), int("spam" in labels), "gold"


def build_rows(db: Session, tenant_id: UUID | None = None) -> list[dict]:
    """One row per event whose latest feedback is exported, oldest feedback first."""
    statement = (
        select(Feedback, Event)
        .join(Event, Event.id == Feedback.event_id)
        .where(Event.text.is_not(None))
        .order_by(Feedback.created_at)
    )
    if tenant_id is not None:
        statement = statement.where(Feedback.tenant_id == tenant_id)
    pairs = db.execute(statement).all()

    latest: dict = {}
    for feedback, event in pairs:
        latest[event.id] = (feedback, event)

    decisions: dict = {}
    if latest:
        rows = db.scalars(
            select(Decision)
            .where(Decision.event_id.in_(list(latest)))
            .order_by(Decision.event_id, Decision.created_at.desc())
        ).all()
        for row in rows:
            decisions.setdefault(row.event_id, row)

    exported: list[dict] = []
    for feedback, event in latest.values():
        y_toxic, y_spam, quality = _labels(feedback, decisions.get(event.id))
        exported.append(
            {
                "text": event.text,
                "y_toxic": y_toxic,
                "y_spam": y_spam,
                "quality": quality,
                "source": SOURCE,
                "neg_legit": int(bool(feedback.neg_legit)),
            }
        )
    exported.sort(key=lambda row: row["text"] or "")
    return exported


def write_csv(rows: list[dict], path: str | Path) -> int:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export ShopShield feedback to CSV")
    parser.add_argument("--out", default="data/feedback_export.csv", help="output CSV path")
    parser.add_argument("--tenant", default=None, help="limit to one tenant id")
    args = parser.parse_args(argv)

    tenant_id = UUID(args.tenant) if args.tenant else None
    with SessionLocal() as db:
        rows = build_rows(db, tenant_id)
    count = write_csv(rows, args.out)
    print(f"wrote {count} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
