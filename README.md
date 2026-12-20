# ShopShield AI

Multi-tenant moderation service for Vietnamese e-commerce reviews and comments.
Reviews come from a store (WooCommerce demo or any platform via API), pass a layered
pipeline (normalize → rules → duplicate/burst → ML model → human review), and end as
`ALLOW`, `REVIEW` or a reversible `HIDE` on the store. Nothing is ever deleted.

The specification is in `specs/` (start with `specs/AGENTS.md` and `specs/docs/10_MILESTONES.md`).

## Current state: M9 — evaluation, load test, final reports

The final model is **InfoXLM-base** (`microsoft/infoxlm-base`, version
`2026-12-18-infoxlm-base-v2`). It was chosen from four trained models on the balanced unified
test set: macro F1 0.9517, toxic F1 0.9384, spam F1 0.9651; the second model is
XLM-RoBERTa-base with macro F1 0.9421 (`dataset-prepare/model_result/FULL_RESULTS.md`).

Evaluation and performance evidence for the final model:

- `reports/eval_2026-12-18.md` / `.json` — offline evaluation with the default policy
  (Vietnamese real rows: 4,888 items; model and system metrics, per-source table, ablation,
  layer attribution; carries the split-id warning).
- `reports/benchmark_2026-12-19.md` — inference benchmark on the RTX 3050 Ti Laptop GPU (earlier 18 Dec run kept at `reports/benchmark_2026-12-18.md`).
- `reports/loadtest_2026-12-19.md` — load test at 20, 50 and 100 req/s with `EXPLAIN_MAX_BACKLOG=50`; all rates meet the 3,000 ms p95 target (18 Dec run with default 200 kept as history).
- `reports/safety_gold_v2_2026-12-19.md` / `.json` — offline safety evaluation on legitimate criticism for `vi` and `en` under production and default policies (0/60 vi and 1/60 en false hides under production; 0/60 both under default; 95% CI reported).
- `reports/errors_2026-12-18.csv` — worst false positives and false negatives for review.
- `reports/LIMITATIONS.md` — known limitations (data, split, performance, product).

## Earlier state: M8 — explanations, feedback export, policy preview

Flagged items now carry an occlusion explanation: for each word of `model_text` the worker
removes the word, scores again and stores the words whose removal drops the score by at least
0.05 (top 5 per label, long texts limited to a 64-word window). The review drawer highlights
those words and says "Words that influenced the score". Explanations are skipped when
`EXPLAIN_ENABLED=false` or when the queued backlog is above `EXPLAIN_MAX_BACKLOG`.

`scripts/export_feedback.py` writes `data/feedback_export.csv` in the data-pipeline-v2 schema
(`text,y_toxic,y_spam,quality,source,neg_legit`): one row per reviewed event, human labels when
the moderator gave them, otherwise `hide`/`confirm` reuses the decision labels and
`keep`/`restore` means both 0.

`POST /v1/policy/simulate` rescoring the last 2000 decisions with a candidate policy returns
the new counts and the flips. The Policy page has a **Preview impact** button for it; nothing
is saved.

## Earlier state: M7 — duplicate, burst and overrides memory

L1.5 is complete. A moderator override or an identical text decided with the same policy and
model version short-circuits the pipeline. Near-duplicates use a 64-bit SimHash of char 5-grams
of `norm_key`, four 16-bit bands in `spam_signatures`, Hamming distance ≤ 3, a 30-day age limit
and revoked signatures ignored. Every auto-`HIDE` writes a `model_hide` signature, a moderator
`confirm` promotes it, and `keep`/`restore` revoke it. Burst counting already ran in M2 and
still upgrades to HIDE only when spam evidence reaches REVIEW. `scripts/simulate.py
--spam-burst` now sends near-identical variants, so the demo exercises the band lookup, not the
exact cache.

## Earlier state: M6 — audit mode

Upload a CSV and scan it before you change anything: `POST /v1/audit` (multipart, max 20 000
rows / 10 MB, required `text`, optional `rating`), `GET /v1/audit/{id}` for progress, and
`GET /v1/audit/{id}/download` for the results CSV. The worker runs the same layers as the live
pipeline, but an audit writes no events, no actions and no memory rows. The job stores a
summary: counts by decision, label and layer, the top 20 flagged rows and an estimate of saved
review time. The Audit screen has drag and drop, a progress bar, the report and the download.

## Earlier state: M5 — dashboard core

The dashboard is now a real app: sign in, see the overview (decisions, auto-hidden, review
load, median latency, share resolved before the model, per-day bars, layer bars, top reasons),
work the review queue with a detail drawer (scores, thresholds, reasons, history, optional
human labels) and keyboard keys `J`/`K` (move), `H` (hide), `R` (restore), `C` (confirm),
`Enter` (keep), bulk keep/hide up to 100 items, browse the decisions log with filters and
cursor paging, edit thresholds and rules, test a text in the playground, manage channels and
API keys, manage the team (admins also manage tenants) and check the runtime status.

New API endpoints: `GET /v1/events` (filters + cursor), `GET /v1/queue?tab=review|hidden`,
`POST /v1/events/{id}/feedback`, `POST /v1/queue/bulk`, `GET /v1/stats/overview`,
`GET /v1/stats/layers`; `/v1/system/model` also reports `queue_depth` and `failed_actions`.

### Walk-through checklist

Run `docker compose up -d db api worker`, seed (`python scripts/seed_demo.py`), then
`cd frontend && npm run dev` and sign in as the demo owner. Check each item:

1. Overview shows the KPI cards, the per-day bars and the layer bars with data.
2. Review queue lists `REVIEW` items; the drawer shows the text, the score bars with
the threshold marks, the reasons and the history.
3. `Enter` keeps an item: it leaves the queue. (The overview cards count decisions in the
last 7 days, so they do not drop when an item is kept.)
4. `H` hides an item: a pending action appears, and the store review moves to hold when the
worker runs (needs a live channel).
5. The hidden tab lists hidden items; `R` restores and `C` confirms the hide.
6. A second action on the same item returns an error message, not a crash.
7. Bulk select two items and keep them; the tab refreshes and shows a count.
8. Decisions log filters by decision, label, layer, review state, visibility and text, and
Next/Previous work; export downloads a CSV of the page.
9. Policy saves a new version; a review threshold above its hide threshold blocks Save.
10. Playground shows the pipeline stop layer, the scores, the evidence and the reasons.
11. Integrations lists the channel and the API keys; a new key is shown once.
12. Team lists users; as admin, Tenants lists the seeded tenant.
13. System shows the model status, the thresholds, the queue depth and the failed actions.
14. Sign out; a moderator sign-in shows no Policy, Integrations, Team or System links.
15. Audit: upload a CSV (drag and drop), watch the progress bar, read the report and the top
flagged rows, then download the results CSV. No events appear in the queue.
16. A newly flagged queue item shows highlighted words in the drawer with the hint text.
17. Policy → Preview impact: changing a threshold shows the changed count and the flips; Save
still stores a new version.

## Earlier state: M4 — actions, WooCommerce and simulator

The worker now also runs a poller and an actions executor: a `woocommerce` channel is polled
every `POLL_INTERVAL_SECONDS`, new reviews become events, and a `HIDE` decision creates a
pending `hide` action that sets the WooCommerce review to `hold` (restore sets `approved`).
A moderator `keep` override cancels a pending hide. Actions retry with backoff
(30 s, 2 min, 10 min, 1 h, 6 h) and then fail. The demo store lives in `infra/woo-demo/`
with its own README, click path for REST keys and run guide.

The credentialed end-to-end demo (store keys → channel → seed reviews → hidden review) is
written up in `infra/woo-demo/README.md`. It needs the REST keys that only the Woo admin UI
can create, so it is a manual step.

## Model state: InfoXLM-base serving

The serving contract is in place and running with the real `microsoft/infoxlm-base` model
(`models/current/`, version `2026-12-18-infoxlm-base-v2`, `MODEL_BACKEND=torch`):
`model_meta.json` validation, `TorchBackend` (dynamic padding, fp16 on CUDA, OOM retry),
`calibrate.py` (`calibration_report.json`, temperatures toxic 1.7135 / spam 1.9733, thresholds
toxic 0.68/0.91, spam 0.50/0.83), `GET /v1/system/model`, `POST /v1/dry-run` with
worker `jobs_loop`, `scripts/benchmark.py`, and `scripts/eval_offline.py`
(`reports/eval_2026-12-18.md`). Both `preprocess_parity.json` and `logit_parity.json` tests pass.

## Requirements

- Docker and Docker Compose
- Python 3.11+
- Node.js 20+

## Run the API

```bash
cp .env.example .env                 # then edit the values and fill the passwords
docker compose up -d db
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python scripts/seed_demo.py          # prints the demo API key once
uvicorn app.main:app --reload --port 8000
curl http://localhost:8000/health     # {"status":"ok","db":true}
```

`/health` returns 200 when the API can reach Postgres, and 503 otherwise.

### Demo data and first requests

`scripts/seed_demo.py` reads the passwords from `.env` (`SHOPSHIELD_*_PASSWORD`) and creates:
admin `admin@shopshield.local` (no tenant), tenant `demo`, its owner `owner@demo.local`,
its moderator `moderator@demo.local`, one default `generic_api` channel, one `simulator`
channel, and one API key.
Run it again and nothing is duplicated; an existing API key is never shown again.

```bash
# log in (JWT)
TOKEN=$(curl -s -X POST localhost:8000/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"owner@demo.local","password":"<SHOPSHIELD_DEMO_OWNER_PASSWORD>"}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')

# ingest a review with the API key (ssk_...) -> 202, or 200 for a duplicate external_id
curl -i -X POST localhost:8000/v1/events \
  -H "Authorization: Bearer ssk_..." -H 'Content-Type: application/json' \
  -d '{"external_id":"rev_123","product":{"id":"22","name":"Case A"},
       "author":{"display_name":"Lan","id":"u_77"},"rating":1,
       "text":"Giao hang nhanh, goi 0901234567"}'

# read the event back (JWT)
curl localhost:8000/v1/events/<event_id> -H "Authorization: Bearer $TOKEN"
```

Notes:
- The tenant always comes from the credential, never from the request body.
- Reviewer identifiers are stored only as an HMAC (`author_key`); emails and phone numbers are not kept.
- The ingestion rate limit (100 req/s, burst 200) and the login throttle (5 failures / 15 min)
  are kept in memory, so they apply per API process. That is enough for the demo; a multi-process
deployment needs a shared store.
- Errors always use `{"error":{"code":"...","message":"...","details":{}}}`.

## Run the worker

```bash
cd backend
python -m app.worker
```

The worker claims events with `FOR UPDATE SKIP LOCKED`, scores each batch in one model call,
and stores one decision per event plus a pending `hide` action when the decision is `HIDE` and
the policy mode is `active`. It also runs the daily retention loop. Set `MODEL_BACKEND=dummy`
while the trained model is absent; with `torch` and no model directory the worker runs
degraded (rules and memory still work, no model scores).

Send simulated reviews to check it end to end:

```bash
python scripts/simulate.py --count 100 --api-key ssk_... --channel-id <simulator channel id>
```

`seed_demo.py` creates a `simulator` channel and prints its id. That channel has no actions,
so simulated `HIDE` decisions do not try to reach a store. Without `--channel-id`, events go
to the `generic_api` channel and its webhook.

Modes: `active` hides, `shadow` stores the decision without an action, `review_only`
turns every `HIDE` into `REVIEW`.

## Model, calibration, reports

```bash
cd backend
python -m app.ml.calibrate --val ../models/current/val_logits.npz \
    --out ../models/current/model_meta.json
python scripts/benchmark.py --csv ../data/test.csv --batch 16,32 --device auto
python scripts/eval_offline.py --split test_v1 --data-dir ../models/current --policy default --out ../reports/ --allow-mismatch
curl localhost:8000/v1/system/model -H "Authorization: Bearer $TOKEN"
curl -X POST localhost:8000/v1/dry-run -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"text":"goi 0901234567","rating":5}'
```

`eval_offline.py` refuses to run when the CSV `split_id` matches the model's `data_split_id`
(use `--allow-mismatch` to override, which prints a warning in the report).
Dry-run needs the worker running; it returns the full trace or 504 `worker_busy`.

## Run the dashboard

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173
npm run build        # typecheck plus production build into frontend/dist
npm run typecheck    # tsc only
```

The dashboard calls `VITE_API_URL` (default `http://localhost:8000`). Set it in
`frontend/.env.local` for another host. The token lives in memory and `sessionStorage`,
and a 401 response sends you back to the login screen.

## Tests and lint

```bash
cd backend
pytest -q
ruff check . && ruff format .
```

Tests use the real Postgres from `docker compose up -d db`; they never use SQLite.

## Whole stack in Docker

Run these commands from the repository root. Before the first start, create the root `.env`
from `.env.example` and set the required secrets and demo passwords. Compose passes these
values to the API and worker containers.

### CPU worker + dashboard

If switching back from GPU mode, stop the GPU worker first:

```bash
docker compose --profile gpu stop worker-gpu
```

```bash
docker compose --profile prod up -d --build
```

This starts `db`, `api`, the default CPU `worker`, and `web` (dashboard at
http://localhost:5173; API at http://localhost:8000).

### GPU worker + dashboard

The host needs the NVIDIA Container Toolkit and Docker GPU support. The GPU configuration
uses `worker-gpu` **instead of** the default CPU `worker`; do not run both workers together.

```bash
# If the CPU worker is already running, stop it before switching modes.
docker compose stop worker
docker compose --profile prod --profile gpu up -d --build db api worker-gpu web
```

The explicit service list is intentional: it selects `worker-gpu` and does not start the
default CPU `worker`. The worker log reports the device actually selected (`cuda` or `cpu`):

```bash
docker compose logs -f worker-gpu
```

### First-time database and demo setup

Compose starts Postgres but does not automatically apply migrations or create the demo users.
After starting either stack above, run these once for a new database (and run the migration
again after an application update that adds migrations):

```bash
docker compose exec api alembic upgrade head
docker compose run --rm --no-deps \
  -v ./backend/scripts:/app/scripts:ro \
  api python scripts/seed_demo.py
```

The seed command uses the API service's environment, including the passwords from `.env`, and
prints the demo API key once. Save that key; it is not shown again. The dashboard demo login
uses the owner email and password configured in `.env`.

### Optional WooCommerce demo store

The WordPress/MariaDB demo is a separate Compose project and is not started by the commands
above:

```bash
cd infra/woo-demo
docker compose up -d
```

The demo store is available at http://localhost:8080. See [infra/woo-demo/README.md](infra/woo-demo/README.md)
for WooCommerce setup and credentials.

To stop the ShopShield stack, run from the repository root:

```bash
docker compose --profile prod --profile gpu stop
```

## Layout

```
backend/    FastAPI app, worker, Alembic migrations, scripts, tests
frontend/   React + Vite + TypeScript + Tailwind dashboard
infra/      WooCommerce demo store compose (M4)
models/     model files, gitignored, mount point for models/current
data/       test CSVs, gitignored
reports/    generated evaluation reports, committed
specs/      the specification (read-only)
docs/       DECISIONS.md decisions log
```

## Notes

- Decisions store the signals that produced them (`reasons`), the evidence flags and the
  thresholds used. Reason codes are plain words such as `contact_phone`, `blacklist_hit`,
  `burst`, `model_spam`, `low_rating_guard`.
- The worker never logs review text, only ids and counts.
- Secrets come only from environment variables. Never commit `.env`, model files or data files.
- The local `backend/.venv` in this repo was created with Python 3.12; the Docker image uses 3.11.
