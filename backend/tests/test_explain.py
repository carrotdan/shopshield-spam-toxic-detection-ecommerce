"""Occlusion explanations (docs/04 §Explanations): offsets must slice the word back."""

from sqlalchemy import select

from app.db.models import Decision
from app.db.session import SessionLocal
from app.ml.backend import Scores
from app.ml.dummy_backend import DummyBackend
from app.ml.explain import explain, occlusion_scores
from app.moderation.pipeline import process_batch
from tests.conftest import bearer
from tests.test_queue import ingest


class WordBackend:
    """`p_spam` depends only on the phone being present, so removing it must drop the score."""

    name = "word"
    version = "word-0"
    device = "cpu"
    max_length = 256

    def predict(self, texts: list[str]) -> list[Scores]:
        return [
            Scores(p_toxic=0.05, p_spam=0.9 if "0901234567" in text else 0.05) for text in texts
        ]

    def occlusion_scores(self, text: str, label: str):  # pragma: no cover - unused here
        return []

    def health(self) -> dict:
        return {"backend": self.name, "version": self.version, "device": "cpu", "loaded": True}


def test_occlusion_offsets_slice_back_to_the_word():
    text = "Mua ngay, goi 0901234567 de dat hang!"
    rows = occlusion_scores(WordBackend(), text, "spam")

    assert len(rows) == len(text.split())
    assert [start for start, _, _ in rows] == sorted(start for start, _, _ in rows)
    phone = next(row for row in rows if text[row[0] : row[1]] == "0901234567")
    assert phone[2] > 0.5


def test_explain_returns_top_words_with_valid_offsets():
    text = "Mua ngay, goi 0901234567 de dat hang!"
    rows = explain(WordBackend(), text, ["spam"])

    assert rows, "the phone must be explained"
    assert all(row["label"] == "spam" and row["drop"] >= 0.05 for row in rows)
    assert len(rows) <= 5
    for row in rows:
        assert text[row["start"] : row["end"]] == row["word"]


def test_long_text_keeps_offsets_of_the_scored_window():
    text = " ".join(["binh thuong"] * 60) + " goi 0901234567 " + " ".join(["ok"] * 20)
    rows = explain(WordBackend(), text, ["spam"])

    assert any(row["word"] == "0901234567" for row in rows)
    for row in rows:
        assert text[row["start"] : row["end"]] == row["word"]


def test_pipeline_stores_explanations_for_flagged_items(client, tenant):
    event_id = ingest(client, tenant, "Mua ngay, goi 0901234567 de dat hang", "exp1")
    process_batch(SessionLocal, DummyBackend(), "test-worker", 32)

    with SessionLocal() as db:
        decision = db.scalar(
            select(Decision)
            .where(Decision.event_id == event_id)
            .order_by(Decision.created_at.desc())
        )
        assert decision is not None
        assert decision.decision == "HIDE"
        words = {row["word"] for row in decision.explain or []}
        assert "0901234567" in words


def test_event_detail_returns_model_text(client, tenant, login):
    event_id = ingest(client, tenant, "Hang ok", "exp2")
    token = login(tenant.owner.email)

    response = client.get(f"/v1/events/{event_id}", headers=bearer(token))

    assert response.status_code == 200, response.text
    assert response.json()["model_text"] == "Hang ok"
