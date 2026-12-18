"""Feedback export to the data-pipeline-v2 schema (M8)."""

import csv

from app.db.session import SessionLocal
from app.ml.backend import Scores
from app.ml.dummy_backend import FixedScoresBackend
from app.moderation.normalize import normalize
from app.moderation.pipeline import process_batch
from scripts.export_feedback import COLUMNS, build_rows, write_csv
from tests.test_queue import feedback, ingest


def reviewed_event(client, tenant, text: str, external_id: str, scores: Scores) -> str:
    event_id = ingest(client, tenant, text, external_id)
    backend = FixedScoresBackend({normalize(text).model_text: scores})
    process_batch(SessionLocal, backend, "test-worker", 32)
    return event_id


def test_export_maps_feedback_to_labels(client, tenant, login, tmp_path):
    kept = reviewed_event(client, tenant, "Hang tot, giao nhanh", "x1", Scores(0.7, 0.05))
    hidden = reviewed_event(client, tenant, "Shop lam an gian doi", "x2", Scores(0.7, 0.05))
    plain_keep = reviewed_event(client, tenant, "Dong goi can than", "x3", Scores(0.7, 0.05))
    token = login(tenant.moderator.email)

    assert (
        feedback(client, token, kept, "keep", human_toxic=True, neg_legit=True).status_code == 200
    )
    assert feedback(client, token, hidden, "hide").status_code == 200
    assert feedback(client, token, plain_keep, "keep").status_code == 200

    with SessionLocal() as db:
        rows = build_rows(db, tenant.tenant_id)
    by_text = {row["text"]: row for row in rows}

    assert by_text["Hang tot, giao nhanh"] == {
        "text": "Hang tot, giao nhanh",
        "y_toxic": 1,
        "y_spam": 0,
        "quality": "human",
        "source": "ShopShield",
        "neg_legit": 1,
    }
    # `hide` without human labels falls back to the decision labels ("toxic").
    assert by_text["Shop lam an gian doi"]["y_toxic"] == 1
    assert by_text["Shop lam an gian doi"]["quality"] == "gold"
    # `keep` without human labels means both heads are 0.
    assert by_text["Dong goi can than"]["y_toxic"] == 0
    assert by_text["Dong goi can than"]["y_spam"] == 0

    target = tmp_path / "feedback.csv"
    assert write_csv(rows, target) == 3
    with target.open(encoding="utf-8") as handle:
        parsed = list(csv.DictReader(handle))
    assert list(parsed[0]) == COLUMNS
    assert len(parsed) == 3
