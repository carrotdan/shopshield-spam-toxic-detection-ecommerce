# 10 — Milestones (execute in order; stop after each and send the milestone report)

Sizes: S ≈ half day, M ≈ 1 day, L ≈ 2 days of agent+human time. **Never cut:** M0–M5, M3's eval harness, M9. **Cut order if late:** M10 → M8 → M7 → M6.
Always read `AGENTS.md` + the listed docs only.

## M0 — Scaffold (S) · docs: 02
Tasks: repo layout from AGENTS.md; `pyproject.toml` with deps; `docker-compose.yml` (db, api, worker; worker is a placeholder that logs and sleeps); FastAPI app with `/health`; Alembic initialised; `ruff` + `pytest` config; Vite+React+TS+Tailwind scaffold building successfully; `.env.example`; README with run commands.
Tests: `/health` returns ok with DB reachable.
Accept: `docker compose up -d db && cd backend && alembic upgrade head && pytest -q` pass; `curl :8000/health`; `cd frontend && npm run build` passes.

## M1 — Data model, auth, ingestion (M) · docs: 05, 08
Tasks: SQLAlchemy models + one Alembic migration for **all** tables in docs/05 (indexes included); security helpers; login/me; tenants (admin) / users (owner) CRUD; API keys; `POST /v1/events` and `/batch` with idempotency and rate limit; error envelope; `scripts/seed_demo.py` (admin, a demo tenant, owner, moderator, a default `generic_api` channel and an API key printed once; passwords from env).
Tests: tenant isolation (A cannot read B → 404); role matrix (moderator cannot PUT policy); API key auth + revoked key rejected; ingest idempotent on duplicate external_id; validation errors use the envelope.
Accept: seed → `curl -H "Authorization: Bearer ssk_..." -d {...} /v1/events` returns 202 and the row exists with `status=queued`.

## M2 — Moderation core + worker (L) · docs: 03, 02 (queue), 04 (DummyBackend only)
Tasks: `normalize.py`, lexicons, `rules.py` (contact evidence, tenant rules), `decide.py` pure function with constants, `pipeline.py` orchestration (L0 → memory/cache → rules → model batch → decide → persist), worker loops (`pipeline_loop`, retention), claim logic with `SKIP LOCKED`, `DummyBackend` and `FixedScoresBackend`, rules + policy CRUD endpoints (`/v1/policy`, `/v1/rules`), shadow/review_only modes. Per-event error isolation.
Tests: golden cases 1–18 as table-driven tests of `decide()` (+ memory cases via injected inputs); normalization cases (docs/03); claim concurrency test (two workers never claim the same row); end-to-end: ingest → worker → decision row for a spam text with phone (Dummy backend) → `HIDE` and an `actions` row.
Accept: seed + `python -m app.worker` processes 100 events from `scripts/simulate.py` into decisions within seconds.

## M3 — Real model + evaluation harness (M) · docs: 04, 09 · **needs `models/current/` (the export from `step10_export_for_serving.py`)**
Tasks: `meta.py` (validate meta, refuse unsafe loads), `TorchBackend` (dynamic padding, fp16, OOM fallback, warm-up), softmax4 adapter, `calibrate.py`, `GET /v1/system/model`, degraded mode, dry-run via ad-hoc jobs (`POST /v1/dry-run`; add a `jobs_loop` to the worker that processes `audit_jobs` with `kind=dryrun`; M6 extends the same loop to `kind=audit`), `scripts/benchmark.py`, `scripts/eval_offline.py` producing `reports/eval_*.md/json` per docs/09 §1–7.
Tests: parity tests from docs/04 (`logit_parity.json`, `clean_text_parity.json`); refuse-to-load when `missing_keys` is non-empty; `eval_offline` leakage guard (`split_id` mismatch → error); softmax4→(toxic,spam) adaptation math; calibration picks thresholds on a synthetic logits file; preprocessing parity against `tests/preprocess_parity.json` if present; degraded mode when `MODEL_DIR` is missing (system keeps running).
Accept: benchmark prints throughput/latency; `eval_offline.py` writes a report; `/v1/dry-run` returns a trace using the real model.
If the model dir is missing: finish the code against Dummy/Fixed backends, mark PARTIAL, list what the human must provide.

## M4 — Actions + WooCommerce + simulator (L) · docs: 06, 02 (actions)
Tasks: adapter registry; WooCommerce adapter (fetch/hide/restore/test); poller loop; actions loop (outbox, backoff, override re-check); channels + api-keys endpoints (encrypted credentials, test connection); `infra/woo-demo/` compose + `setup.sh` + README (click-path for REST keys); `scripts/woo_seed_reviews.py`; `scripts/simulate.py`; generic API channel with outbound webhook (P1, last).
**Spike first** (≤ 1 hour): confirm Woo REST auth over local HTTP and pretty permalinks; record the result in DECISIONS.md.
Tests (use `respx`, no live store): pagination + `after` cursor + overlap dedupe; HTML stripping; hide → PUT `hold`, restore → PUT `approved`; 404 non-retryable, 500 retryable with backoff; override `keep` cancels a pending hide.
Accept (manual, document in README): start store → create keys → add channel → run `woo_seed_reviews.py` → spam review disappears from the storefront within ~30 s (poll interval + processing) and shows `hidden` in the DB.

## M5 — Dashboard core (L) · docs: 07, 05
Backend endpoints: queue, feedback transitions, bulk, events list/detail, stats, system. Frontend: login, layout/nav by role, Overview, Review queue + drawer + feedback, Decisions log, Policy & rules (no impact preview yet), Integrations, Team/Tenants, Playground, System.
Tests: feedback transitions table (REVIEW/keep, REVIEW/hide, hidden/restore, hidden/confirm, invalid→409) including override + signature side effects and the resulting action rows; stats endpoints return consistent counts.
Accept: `npm run build` + `typecheck`; walk-through checklist in README (login as each role; keep/hide/restore work against the demo store).

## M6 — Audit mode (M) · docs: 05, 07
Tasks: CSV upload → `audit_jobs/audit_items`; the worker processes them with the **same pipeline** (no actions, no tenant memory writes, no events rows), progress updates; report summary JSON (counts by decision/label/layer, top 20 flagged, time-saved estimate); download CSV; Audit screen.
Tests: a 200-row CSV processes fully; oversize/invalid CSV rejected; audit never creates `actions` or `events`.

## M7 — Duplicate, burst, overrides memory (M) · docs: 03 (L1.5), 05
Tasks: SimHash + band lookup, `spam_signatures` writes (HIDE and moderator confirm), exact-text cache, overrides lookup, burst query, combination rules; `scripts/simulate.py --spam-burst` scenario.
Tests: simhash Hamming ≤ 3 for light variants (changed phone digits, extra punctuation) and > 3 for unrelated text; band candidate lookup finds the neighbor; revoked signature ignored; golden 11–14.

## M8 — Explain, feedback export, policy preview (M) · docs: 04 (explain), 05, 07
Tasks: occlusion explanations for flagged items (skip under backlog); drawer highlights; `scripts/export_feedback.py` → CSV in data-pipeline-v2 schema (`text, y_toxic, y_spam, quality=human/gold, source=ShopShield, neg_legit`); `/v1/policy/simulate` + UI preview.
Tests: occlusion returns offsets that slice back to the word; export maps feedback to labels (keep→ both 0 unless human labels given; hide→ the human labels or the decision labels); simulate reproduces stored decisions when given the stored policy.

## M9 — Evaluation, load test, final reports (M) · docs: 09, 11
Tasks: run the full eval on the final model (+ gold set if present); `scripts/loadtest.py`; generate `reports/*`; write `reports/LIMITATIONS.md`; README polish (architecture picture, run guide, demo guide).
Accept: all reports exist per docs/09 acceptance.

## M10 — Stretch (only if time remains)
Semantic similarity layer (embedding of the fine-tuned model's pooled output + pgvector; **may escalate to REVIEW; may HIDE only for a ≥0.97-similar neighbour confirmed by a moderator**), local-LLM resolver for the gray zone (interface `UncertaintyResolver`, no-op default; enable only if it beats the baseline on the gold set), Prometheus metrics, ONNX/CPU export, Facebook adapter.
