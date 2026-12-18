# 02 — Architecture

## Components
```
 Store (WooCommerce / any platform)                         Dashboard (React SPA)
   │  ▲  hide/restore (REST)  ▲                                   │ JWT
   │  │                       │                                   ▼
   │  └──────────── actions executor ◄── outbox (actions) ──┐   ┌──────────┐
   ▼ poll / POST /v1/events                                 │   │   API    │ FastAPI (no model)
┌──────────┐   insert event   ┌───────────────┐   claim      │   └────┬─────┘
│ poller / │ ───────────────► │   PostgreSQL  │ ◄────────────┘        │ SQL
│ ingestion│                  │ events,       │ ◄─────────────────────┘
└──────────┘                  │ decisions,    │
                              │ actions, ...  │   claim batch (SKIP LOCKED)
                              └───────▲───────┘ ───────────────────────────►┌─────────────────────────┐
                                      └────── decisions, actions, signatures │ WORKER (1 process)       │
                                                                            │ L0 normalize             │
                                                                            │ L1 rules / memory        │
                                                                            │ L1.5 dup / burst         │
                                                                            │ L2 model (GPU/CPU batch) │
                                                                            │ decide() → persist       │
                                                                            │ loops: pipeline, poller, │
                                                                            │ actions, retention       │
                                                                            └─────────────────────────┘
```
- **API process** (`uvicorn`): auth, CRUD, queue actions, stats, enqueues audit/dry-run jobs. Never imports torch.
- **Worker process** (`python -m app.worker`): runs five asyncio loops in one process: `pipeline_loop`, `jobs_loop` (dry-run/audit), `poller_loop`, `actions_loop`, `retention_loop`. Model inference runs in a thread executor so loops stay responsive.
  Run exactly **one worker on GPU**. On CPU you may run several.
- **Postgres**: source of truth and queue. Image `postgres:16` (use `pgvector/pgvector:pg16` only if the P2 semantic layer is built).

## Stack (do not add other libraries without a DECISIONS.md line)
Backend: Python 3.11, FastAPI, uvicorn, SQLAlchemy 2.x with the **sync** engine + psycopg3 (API uses normal sync routes; the worker runs DB work via `asyncio.to_thread`, HTTP via async httpx), Alembic, Pydantic v2, pydantic-settings,
PyJWT, argon2-cffi, cryptography (Fernet), httpx, PyYAML, beautifulsoup4 (HTML strip), numpy, torch, transformers, python-multipart.
Dev: pytest, respx, ruff. Optional later: onnxruntime, prometheus-client.
Frontend: React 18, Vite, TypeScript, Tailwind CSS, react-router-dom, @tanstack/react-query, recharts. No UI kit required (plain Tailwind components).

## Configuration (env, loaded by `config.py`; provide `.env.example`)
| Var | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://shopshield:shopshield@localhost:5432/shopshield` | |
| `JWT_SECRET` | (required) | ≥32 chars |
| `JWT_TTL_MINUTES` | `720` | single access token, no refresh |
| `SECRETS_KEY` | (required) | Fernet key for channel credentials |
| `MODEL_DIR` | `models/current` | contains HF files + `model_meta.json` |
| `MODEL_BACKEND` | `torch` | `torch` \| `dummy` |
| `MODEL_DEVICE` | `auto` | `auto` picks CUDA if available else CPU |
| `BATCH_SIZE` | `32` | events claimed per worker iteration |
| `INFER_SUBBATCH` | `16` | max sequences per forward pass |
| `POLL_INTERVAL_SECONDS` | `15` | |
| `EXPLAIN_ENABLED` | `true` | occlusion for flagged items (P1) |
| `EXPLAIN_MAX_BACKLOG` | `200` | skip explain if queued events exceed this |
| `RETENTION_DEFAULT_DAYS` | `90` | |
| `ALLOW_PRIVATE_URLS` | `true` | set `false` in any public deployment (SSRF guard) |
| `CORS_ORIGINS` | `http://localhost:5173` | |
| `MANUAL_SECONDS_PER_ITEM` | `10` | assumption used by audit "time saved" estimate |

## Queue mechanics (events)
Claim (worker, every 200 ms when idle, immediately again when a full batch was returned):
```sql
UPDATE events SET status='processing', locked_at=now(), locked_by=:worker, attempts=attempts+1
WHERE id IN (
  SELECT id FROM events
  WHERE status='queued' OR (status='processing' AND locked_at < now() - interval '2 minutes')
  ORDER BY received_at
  FOR UPDATE SKIP LOCKED
  LIMIT :n)
RETURNING *;
```
After `attempts >= 3` set `status='failed'`, store `error`. A pipeline failure for one event must not fail the batch: catch per event.
Persisting a result is **one transaction**: insert `decisions`, update `events` (`status='done'`, `visibility`, `review_state`), insert `actions` (if HIDE and mode=`active`), insert `spam_signatures` (if HIDE).
The `actions` table is an **outbox**: the actions loop claims due rows the same way, calls the channel adapter, retries with exponential backoff (30 s, 2 min, 10 min, 1 h, 6 h; then `failed`).

## Performance design (required, this is what "optimized" means here)
1. **Short-circuit cheap layers first**: empty/emoji-only text, moderator override, exact-text cache hit, tenant blacklist `hide` → no model call.
2. **Batch the model**: collect the survivors of the batch, sort by token length, run sub-batches of `INFER_SUBBATCH` with **dynamic padding** (never pad to 256 unless needed), `torch.inference_mode()`, fp16 autocast on CUDA, model warmed up at start.
3. **Exact-text cache**: key `(tenant_id, text_hash, policy_version, model_version)` → reuse previous machine decision (table lookup in `decisions` via `events.text_hash`, newest within 7 days). Spam floods repeat texts.
4. **Index everything the hot path touches** (see docs/05).
5. **Explanations are computed only for flagged items** and skipped under backlog.
6. Ingestion endpoint does one insert and returns 202 — target p95 ≤ 100 ms.

## Failure behaviour
- Model fails to load/predict → **degraded mode**: pipeline runs without L2; decisions use `degraded_no_model` rules (docs/03). Worker keeps running; `/v1/system/model` shows `degraded`.
- Store unreachable → actions retry with backoff; events stay `done` but `visibility` unchanged; dashboard shows a failing-actions banner.
- Worker crash → `processing` rows older than 2 minutes are reclaimed. All steps are idempotent (`PUT status`, unique `(tenant_id, channel_id, external_id)`).

## Deployment
`docker compose up` runs `db`, `api`, `worker`, `web` (profile `prod`). The worker needs the GPU: compose service uses `deploy.resources.reservations.devices` (nvidia) behind a compose profile `gpu`; the default profile runs CPU.
Public demo without budget: run locally and expose with a free tunnel (Cloudflare Tunnel or ngrok; check current free limits). Record a backup demo video. Do not build cloud infra.
