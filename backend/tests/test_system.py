"""Dry-run jobs and model status (docs/05 endpoints)."""

import json

from sqlalchemy import select

from app.config import settings
from app.db.models import AuditItem, AuditJob
from app.db.session import SessionLocal
from app.ml.dummy_backend import DummyBackend
from app.worker.loops import process_dry_runs
from tests.conftest import bearer


def test_dry_run_job_runs_through_the_pipeline_and_stores_a_trace(client, tenant):
    # The HTTP route waits for the worker; here the job is queued the same way and processed
    # directly by the loop function, because no worker runs inside the test process.
    with SessionLocal() as db:
        job = AuditJob(tenant_id=tenant.tenant_id, kind="dryrun", status="queued", total=1)
        db.add(job)
        db.flush()
        db.add(AuditItem(job_id=job.id, row_idx=0, text="Hang ok, goi 0901234567", rating=5))
        db.commit()
        job_id = job.id

    assert process_dry_runs(DummyBackend(), SessionLocal) == 1

    with SessionLocal() as db:
        job = db.get(AuditJob, job_id)
        item = db.scalar(select(AuditItem).where(AuditItem.job_id == job_id))
        assert job.status == "done"
        assert job.processed == 1
        assert item.decision == "HIDE"
        assert item.p_spam == 0.9
        trace = item.trace
        assert trace["decision"] == "HIDE"
        assert trace["evidence"]["phone"] is True
        assert trace["thresholds"]["spam"]["hide"] == 0.85
        assert trace["model_version"] == "dummy-0"
        assert any(reason["code"] == "model_spam" for reason in trace["reasons"])
        assert "text" not in trace


def test_system_model_reports_degraded_without_a_model(
    tmp_path, monkeypatch, client, tenant, login
):
    monkeypatch.setattr(settings, "MODEL_DIR", str(tmp_path / "absent"))
    token = login(tenant.owner.email)

    response = client.get("/v1/system/model", headers=bearer(token))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert body["reason"]
    assert body["thresholds"]["spam"]["hide"] == 0.95


def test_system_model_uses_the_tenant_policy_thresholds(
    tmp_path, monkeypatch, client, tenant, login
):
    monkeypatch.setattr(settings, "MODEL_DIR", str(tmp_path / "absent"))
    token = login(tenant.owner.email)
    policy = {
        "toxic": {"review": 0.6, "hide": 0.95},
        "spam": {"review": 0.62, "hide": 0.97},
    }
    assert client.put("/v1/policy", headers=bearer(token), json=policy).status_code == 200

    body = client.get("/v1/system/model", headers=bearer(token)).json()

    assert body["thresholds"]["spam"] == {"review": 0.62, "hide": 0.97}


def test_system_model_reports_ok_when_meta_and_files_exist(
    tmp_path, monkeypatch, client, tenant, login
):
    model_dir = tmp_path / "current"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "model.safetensors").write_bytes(b"")
    meta = {
        "version": "2026-12-01-test",
        "arch": "xlm-roberta-base",
        "head_type": "multilabel2",
        "label_order": ["toxic", "spam"],
        "max_length": 256,
        "preprocess": "clean_text_v1",
        "temperature": {"toxic": 1.0, "spam": 1.0},
        "thresholds": {
            "toxic": {"review": 0.55, "hide": 0.9},
            "spam": {"review": 0.5, "hide": 0.85},
        },
    }
    (model_dir / "model_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(settings, "MODEL_DIR", str(model_dir))
    token = login(tenant.owner.email)

    body = client.get("/v1/system/model", headers=bearer(token)).json()

    assert body["status"] == "ok"
    assert body["version"] == "2026-12-01-test"
    assert body["max_length"] == 256
    assert body["thresholds"]["spam"]["hide"] == 0.85


def test_moderator_cannot_read_system_model(client, tenant, login):
    token = login(tenant.moderator.email)

    assert client.get("/v1/system/model", headers=bearer(token)).status_code == 403
