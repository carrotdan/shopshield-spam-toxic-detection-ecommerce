"""CSV audit jobs: full run, limits and the no-side-effects rule (docs/05, docs/07)."""

import csv
import io

from sqlalchemy import func, select

from app.db.models import Action, AuditItem, AuditJob, Event
from app.db.session import SessionLocal
from app.ml.dummy_backend import DummyBackend
from app.worker.loops import process_jobs
from tests.conftest import bearer

VALID_ROWS = [
    "Hang tot, giao nhanh, dong goi can than",
    "Mua ngay gia re, goi 0901234567 de dat hang",
    "Do ngu that, khong bao gio mua lai",
    "San pham binh thuong, dung nhu mo ta",
]


def make_csv(rows: list[dict], columns: tuple[str, ...] = ("text", "rating")) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns))
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode()


def upload(client, token: str, payload: bytes, name: str = "reviews.csv"):
    return client.post(
        "/v1/audit",
        headers=bearer(token),
        files={"file": (name, payload, "text/csv")},
    )


def counts():
    with SessionLocal() as db:
        return {
            "events": db.scalar(select(func.count()).select_from(Event)),
            "actions": db.scalar(select(func.count()).select_from(Action)),
        }


def test_two_hundred_rows_process_fully(client, tenant, login):
    rows = [
        {"text": VALID_ROWS[index % len(VALID_ROWS)] + f" lan {index}", "rating": 5}
        for index in range(200)
    ]
    token = login(tenant.moderator.email)
    before = counts()

    response = upload(client, token, make_csv(rows))

    assert response.status_code == 202, response.text
    job = response.json()
    assert job["status"] == "queued"
    assert job["total"] == 200

    assert process_jobs(DummyBackend(), SessionLocal) == 1

    status = client.get(f"/v1/audit/{job['id']}", headers=bearer(token))
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "done"
    assert body["processed"] == 200
    summary = body["summary"]
    assert summary["total"] == 200
    assert sum(summary["by_decision"].values()) == 200
    assert sum(summary["by_layer"].values()) == 200
    assert len(summary["top_flagged"]) <= 20
    assert summary["time_saved_seconds"] == summary["auto_resolved"] * 10

    with SessionLocal() as db:
        items = db.scalars(select(AuditItem).where(AuditItem.job_id == job["id"])).all()
        assert len(items) == 200
        assert all(item.decision for item in items)
        assert all(item.trace for item in items)

    assert counts() == before

    download = client.get(f"/v1/audit/{job['id']}/download", headers=bearer(token))
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    lines = download.text.strip().splitlines()
    assert len(lines) == 201
    assert lines[0].startswith("row_idx,text,rating,decision")


def test_bad_csv_is_rejected(client, tenant, login):
    token = login(tenant.owner.email)

    no_text = make_csv([{"body": "hello"}], ("body",))
    response = upload(client, token, no_text)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"

    empty = make_csv([{"text": "", "rating": 5}])
    assert upload(client, token, empty).status_code == 400

    too_many = make_csv([{"text": "spam", "rating": 5} for _ in range(20_001)])
    response = upload(client, token, too_many)
    assert response.status_code == 400
    assert response.json()["error"]["details"]["max_rows"] == 20_000

    too_big = b"text,rating\n" + b"x" * (10 * 1024 * 1024 + 1)
    assert upload(client, token, too_big).status_code == 413

    with SessionLocal() as db:
        jobs = db.scalars(select(AuditJob).where(AuditJob.tenant_id == tenant.tenant_id)).all()
        assert jobs == []


def test_audit_jobs_are_tenant_scoped(client, tenant, other_tenant, login):
    token = login(tenant.owner.email)
    created = upload(client, token, make_csv([{"text": VALID_ROWS[0], "rating": 5}])).json()

    other = client.get(
        f"/v1/audit/{created['id']}", headers=bearer(login(other_tenant.owner.email))
    )
    assert other.status_code == 404
    assert (
        client.get(
            f"/v1/audit/{created['id']}/download", headers=bearer(login(other_tenant.owner.email))
        ).status_code
        == 404
    )
