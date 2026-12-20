# Decisions log

One line per decision that the specs leave open.

## M0 — Scaffold

- **App lives at the repository root, specs stay in `specs/`.** `specs/AGENTS.md` describes the layout as `shopshield/`; this repo already holds the spec package in `specs/`, so `backend/`, `frontend/`, `docker-compose.yml` and the other layout entries sit at the root, and `specs/` is the read-only docs tree that the milestones reference. `AGENTS.md` is copied to the root for agents.
- **No placeholder modules for later milestones.** Only the directories of the layout exist; `api/*.py`, `moderation/*.py` and the other modules are created by the milestone that needs them, so empty stubs never look like finished work.
- **Alembic baseline `0001_baseline` is empty.** It only creates `alembic_version`; all tables arrive in M1 as the single migration docs/05 asks for.
- **`/health` returns `{"status": "ok", "db": true}` with 200; 503 with `{"status": "error", "db": false}` when the DB query fails.** M0 returned the string `"ok"`; M1 follows the exact shape in docs/05.
- **Frontend pinned to React 18.3** (the Vite template defaults to React 19) to match docs/02 §Stack.
- **Tailwind v3** (not v4) because docs/02 §Stack names Tailwind CSS and v3 needs no extra config plugins.
- **Paths in `config.py` are repo-relative with the backend as cwd** (`MODEL_DIR=../models/current`), matching the default in docs/02 and the `cd backend` run commands.

## M1 — Data model, auth, ingestion

- **`tenants.tenant_salt` is added to the table in docs/05.** docs/08 requires a per-tenant random salt for `author_key`; docs/05's column list omits it. 64 hex chars, generated when the tenant is created.
- **`GET /v1/events/{id}` is built in M1**, because the isolation tests need a read endpoint. The list endpoint with cursor pagination waits for M5.
- **`DELETE /v1/users/{id}` deactivates the user (`is_active=false`) instead of deleting the row**, so `feedback` and `audit_log` keep their references. Deactivating yourself is rejected with 400.
- **`DELETE /v1/api-keys/{id}` sets `revoked_at`; `POST` returns the full `ssk_...` key once.** Key prefixes are not unique in the schema; a lookup by prefix is followed by an HMAC comparison of the secret.
- **`channels.config_enc` stays NULL until M4.** Fernet helpers (`encrypt_json`/`decrypt_json` in `core/security.py`) exist, but no channel credentials exist yet.
- **Rate limits are in memory:** 100 req/s with burst 200 per API key (docs/05) and 5 failed logins per 15 min per IP+email (docs/08). Both need a shared store if the API ever runs in more than one process.
- **`JWT_SECRET` and `SECRETS_KEY` are required settings** (no defaults, minimum 32 characters), per docs/02. The API refuses to start without them.
- **Ingestion stores `author_key` only when `author.id` is present.** `author.display_name` is kept for the dashboard.
- **The demo seed is idempotent and never reprints a key.** It creates a new key only when the tenant has none.

## M2 — Moderation core and worker

- **`text_hash` and `norm_hash` follow docs/03 and are computed at ingestion** with `normalize()`: `sha1(model_text.lower())` and `sha1(norm_key)`. M1 hashed the raw text with SHA-256; that placeholder is gone.
- **The three regexes live in `moderation/patterns.py`.** docs/03 lists them under `rules.py`; a separate module avoids a circular import between `normalize.py` (URL replacement in `norm_key`) and `rules.py`.
- **`Result` has an extra `thresholds` field.** docs/03 asks every result to store the thresholds actually used (for the M8 policy preview); the `types.py` sketch omits it.
- **Memory short-circuits build their `Result` directly instead of calling `decide()`** (empty text, moderator override, blacklist `hide`). `decide()` with `scores=None` means "degraded model" and must not add a `degraded_no_model` reason to a blacklist decision.
- **Near-duplicate SimHash, band lookup and `spam_signatures` writes are M7.** M2 runs overrides, the exact-text cache and burst counting; `decide()` already accepts an injected `near_dup` signal (golden case 14).
- **The exact-text cache requires the same `policy_version` and `model_version`, and ignores shadow decisions.** It also skips the event itself, so re-ingesting the same text does not copy its own result.
- **Regex rules are validated on save** (length ≤ 200, nested quantifiers rejected) because Python `re` has no timeout. The 20 ms budget is best effort: input is capped at 3 000 characters and patterns are pre-checked.
- **Retention runs daily in the worker** with one SQL statement that uses each tenant's `retention_days`; old `audit_items` are deleted in the same pass.
- **`MODEL_BACKEND=dummy` for M2.** With `torch` the worker falls back to degraded mode, because `torch_backend.py` arrives in M3.
- **A pipeline failure per event does not fail the batch.** The event returns to `queued` and becomes `failed` after 3 attempts, with the exception class name as `error` (never the text).

## M3 — Real model and evaluation harness

- **`ml/postprocess.py` holds the pure score maths** (temperature, sigmoid, softmax4 -> toxic/spam) so `calibrate.py`, `TorchBackend` and tests share one implementation and no test needs torch to check the maths.
- **The API never imports torch.** `GET /v1/system/model` reads `model_meta.json` plus `config.json` and a weights file to decide `ok`/`degraded`; `device` is the configured preference, not a probed device.
- **`audit_jobs` has no lock columns**, so the worker claims only rows with `status='queued'` (`SKIP LOCKED`) and does not reclaim a stale `processing` job. M6 adds progress and reclaim.
- **`POST /v1/dry-run` waits up to 8 s for the worker** (docs/05) and returns 504 `worker_busy` with the `job_id`; the job still finishes in the background.
- **A dry-run trace stores hashes, not text**, and runs the same `decide()` and rules as the pipeline (no overrides or exact cache, because a dry-run has no event).
- **`eval_offline.py` ablation:** `rules only` calls `decide()` with `scores=None`; `model only` drops evidence and rule signals; `rules + model (full)` is the normal path.
- **Reports produced with `DummyBackend` are not committed.** The smoke run writes to `/tmp/reports`; `reports/` stays reserved for real-model numbers in M9.
- **`calibrate.py` filters to `--lang vi` and excludes `synthetic,foreign` by default**, aborts below 100 known positives per head, and writes `calibration_report.json` next to `model_meta.json`.
- **`TorchBackend` refuses word-segmentation models** (`needs_word_segmentation: true`) as docs/04 requires, and reports the reason through `health()`.

## M4 — Actions, WooCommerce, simulator

- **Spike result (Woo REST over local HTTP): no workaround needed.** The demo store answers `/wp-json/` with 200 and `/wp-json/wc/v3/products/reviews` with 401, so pretty permalinks resolve. A temporary mu-plugin (written, tested, then deleted) showed PHP receives both `PHP_AUTH_USER` and `HTTP_AUTHORIZATION` over plain HTTP on this Apache/mod_php image, so Basic auth works without caddy or the query-string fallback.
- **The store's REST keys must still be made in the Woo admin UI.** No key is created by code or by writing the database.
- **`setup.sh` calls wp-cli through `php -d memory_limit=1G`.** The `wordpress:cli` image caps PHP at 128 MB and `wp wc product create` runs out; `--memory-limit` alone does not raise the PHP limit.
- **`DELETE /v1/channels/{id}` returns 409 when the channel already has events** (the foreign key is RESTRICT), so the owner pauses it instead of losing history.
- **A cancelled hide has no status of its own** (`actions.status` is pending/done/failed): it becomes `done` with `last_error = "cancelled by moderator keep"` and the event stays visible.
- **The override re-check reads `event.norm_hash`** and runs only before a `hide`, which is the only action that could remove a review a moderator already approved.
- **Consecutive poll failures are counted in memory** (the `channels` table has no counter column), so a worker restart resets the counter; 5 failures set `status=error`.
- **Product names are cached for 10 minutes per adapter instance** and fetched only for reviews that come without a name.

## M5 — Dashboard core

- **Moderator feedback is `POST /v1/events/{id}/feedback`**, as docs/05 §Feedback transitions defines it. The queue bulk endpoint (`POST /v1/queue/bulk`, max 100 ids) calls the same transition function row by row, so a bulk request returns per-id results and never aborts the whole batch.
- **The transition matrix is enforced in the API** and returns 409 on any other case: `REVIEW`+pending accepts `keep`/`hide` only; `hidden` accepts `restore`/`confirm` only. Every accepted action writes one `feedback` row and sets `review_state=resolved`.
- **`hide`/`confirm` create a pending `actions` row; `keep`/`restore` cancel instead.** `keep` sets `actions.status=done` with `last_error="cancelled by moderator keep"` for a pending hide on the event (M4 executor rule) and never touches the store by itself; visibility changes only when the executor succeeds.
- **The override row is upserted on `(tenant_id, norm_hash)`.** `keep`/`restore` store `outcome=keep` with a NULL label; `hide`/`confirm` store `outcome=hide` with the human label (human spam > human toxic > the decision's first label).
- **`confirm` on a hidden item promotes or creates a `spam_signatures` row with `source=moderator_confirmed`; `keep`/`restore` set `revoked_at`.** The signature bands come from a new `simhash_bands()` helper in `moderation/dedup.py` (64-bit SimHash over char 5-grams of `norm_key`, blake2b digest_size=8, four 16-bit bands); texts under 20 chars or 5 tokens get no signature. The M7 near-duplicate lookup will read the same table.
- **`spam_signatures.simhash` is stored as a signed BIGINT value** (the unsigned 64-bit value is folded into the signed range), because the table column is `BIGINT`.
- **`GET /v1/events` filters run on the newest decision subquery** for `decision`/`layer` and on `EXISTS(...)` with `labels @>` for `label`. Cursor pagination is keyset over `(received_at desc, id desc)` with an opaque base64 cursor from `core/pagination.py`; `from`/`to` are ISO timestamps on `received_at`.
- **`GET /v1/stats/overview` and `/v1/stats/layers` are raw SQL aggregations scoped to the principal's tenant** over the last `days` (default 7). `share_before_model` counts decisions whose layer is not `l2_model`. Reason counts read `decisions.reasons->0->>'code'`, the primary reason of each decision.
- **`/v1/system/model` now also returns `queue_depth` (events `queued`/`processing`) and `failed_actions`** for the tenant; an admin without a tenant sees 0, because the counts are tenant-scoped.
- **The dashboard keeps the access token in memory plus `sessionStorage`**, and a 401 response clears it and returns to the login screen. There is no refresh token (docs/02 issues the access token only).
- **Roles gate the navigation and the routes**: owner sees everything; moderator sees Overview, Review queue, Decisions, Playground; admin sees Team (Tenants) and System. docs/07 lists `/audit` as an M6 screen, so it has no route yet.
- **Policy & rules has no impact preview in this milestone** (docs/07 M6 item); the page says so. The decisions log exports the current page as CSV, not 5 000 rows, because the export job endpoint is M6.

## M6 — Audit mode

- **The CSV audit routes live in `app/api/audit.py` next to `write_audit`**, because the spec layout names that module for both jobs; a second module with the same name is not possible.
- **CSV rules:** a UTF-8 file with a `text` column (case-insensitive header); optional `rating`, `author`, `product`. Rows with empty text are skipped silently, `rating` outside 1–5 becomes NULL, more than 20 000 text rows is 400 with `details.max_rows`, a body over 10 MB is 413. The `author` and `product` columns are accepted but not stored, because `audit_items` has no such columns.
- **One jobs pass handles `dryrun` first, then `audit` rows**, so the worker needs no second loop. Audit progress is committed every 50 rows; dry-run jobs stay in one transaction.
- **Audit uses `preview()` and writes only `audit_items`**, so no `events`, `actions`, `overrides`, exact-text cache or `spam_signatures` rows appear. The full trace stays on the item for later explain work; only the first 500 characters of a flagged row go into the summary.
- **`auto_resolved` is APPROVE + HIDE**, and `time_saved_seconds = auto_resolved × 10`. The assumption of 10 s per item is a constant (`MANUAL_SECONDS_PER_ITEM`) and the Audit screen lets the human change the seconds in the display only, with a visible note that the number is an assumption.
- **The download returns 409 until the job is `done`**, and always includes `row_idx,text,rating,decision,labels,p_toxic,p_spam,layer`.
- **Audit jobs are tenant-scoped**: another tenant gets 404 for both status and download, like every other tenant table.

## M7 — Duplicate, burst and overrides memory

- **SimHash is computed from `norm_key(norm_text)` with the same helper that M5 uses for signature writes** (`bands_for_norm_key`, `simhash_bands`). `spam_signatures.simhash` stays a signed BIGINT, so `hamming()` masks both values to 64 bits before the XOR popcount.
- **The near-duplicate lookup reads only live signatures**: same tenant, `revoked_at IS NULL`, `created_at` within 30 days, and any of the four 16-bit bands equal. It keeps the smallest Hamming distance ≤ 3 and puts `neighbor_source`, `distance` and `neighbor_event_id` in the `near_dup` signal meta, which `decide()` already uses for the combination rule.
- **`near_dup` runs after the rules and before burst**, so a blacklist `hide` still short-circuits and skips the lookup, as docs/03 says.
- **An auto-hide writes one `model_hide` signature per event; a HIDE with `shadow=true` writes none.** If a signature row already exists for the event (for example after a restore), the write is a no-op instead of un-revoking a moderator decision.
- **`scripts/simulate.py --spam-burst` now varies the burst text slightly** (trailing punctuation and spaces), so burst items reach the band lookup instead of matching the exact-text cache.
- **Golden cases 11–14 were already table-driven in M2 with an injected `near_dup`/`burst` signal.** M7 keeps them and adds the real band-lookup tests; the pure `decide()` rules did not change.
- **The 30-day signature age and the Hamming limit are module constants** (`SIGNATURE_MAX_AGE_DAYS`, `NEAR_DUP_MAX_HAMMING`) in `moderation/dedup.py`, not tenant policy, because docs/03 fixes them and the policy schema has no key for them.

## M8 — Explain, feedback export, policy preview

- **Occlusion is implemented once, in `ml/explain.py`, using `backend.predict()`.** Every backend
  `occlusion_scores(text, label)` delegates to it, so `DummyBackend`, `FixedScoresBackend` and
  `TorchBackend` share the same windowing and offset rules. One `predict()` call scores all
  word-removal variants of a window, so the real backend still batches.
- **Offsets always point into `model_text`**, never into a window-local copy, so the drawer can
  highlight the full text. `GET /v1/events/{id}` now returns `model_text` (built with
  `build_views`) for that reason; the drawer highlights `model_text` when present.
- **The backlog check compares the count of `queued`/`processing` events (all tenants) with
  `EXPLAIN_MAX_BACKLOG`.** The skip conditions come from settings (`EXPLAIN_ENABLED`,
  `EXPLAIN_MAX_BACKLOG`), and a failed explanation is logged and dropped, never fails the event.
- **Explanations are stored for REVIEW and HIDE only, on the newest decision row**; `APPROVE`
  and short-circuit decisions get `explain=NULL`. Shadow decisions also get explanations.
- **Export quality labels: `human` when the moderator gave `human_toxic`/`human_spam`,
  otherwise `gold`.** docs/10 gives the column as `quality=human/gold` but not the rule; `gold`
  marks labels derived from the reviewed decision, `human` marks explicit moderator labels.
- **The export uses the latest feedback per event** and skips events whose text is NULL
  (retention). Columns are exactly `text,y_toxic,y_spam,quality,source,neg_legit`.
- **`/v1/policy/simulate` replays the newest decision of the last 2000 decision rows.** It
  rebuilds `decide()` inputs from stored `p_toxic`/`p_spam`, `evidence` and the stored reasons:
  model-layer and `decide()`-added reason codes are dropped, and `burst`/`near_dup` are fed
  back with their base `REVIEW` severity so `decide()` can upgrade them again.
- **Memory short-circuits (`layer=l1_memory`) and rows that fail to replay are counted in
  `skipped` and kept at their stored decision**, because an override cannot be reproduced by
  `decide()`. The response returns `counts`, `current_counts`, `flips`, `changed`, `skipped`.
- **The preview requires the owner role**, like `PUT /v1/policy`, and writes nothing.

## Post-M8 review fixes (group A)

- **A crashed action counts as a failed attempt.** If the adapter raises, `run_actions` records
  `last_error = "error: <ClassName>"`; at `attempts >= MAX_ATTEMPTS` the action becomes `failed`,
  before that it stays `pending` for the next backoff. Without this the row stayed `pending`
  forever.
- **The `simulator` channel type has a real adapter and never writes actions.** Simulated events
  on a `simulator` channel store decisions only (docs/06), so a `HIDE` creates no outbox row and
  no webhook call. `scripts/seed_demo.py` creates that channel, and `scripts/simulate.py` takes
  `--channel-id` (or `SHOPSHIELD_CHANNEL_ID`); without it, events go to the `generic_api` channel.
- **The overview KPIs stay windowed.** `needs_review` and `auto_hidden` count decisions in the
  last `days` (docs/07 says "last 7 days"), so they do not drop when a moderator keeps an item.
  README step 3 said they do; the README now states the window.
- **`user.create` no longer writes the email into `audit_log.meta`.** docs/08 forbids emails in
  logs; `entity_id` identifies the user. No other audit call writes an email.
- **Open items from this review are listed in `reports/review/CODE_AUDIT_M0_M8.md`.** Group B and
  Group C have since been resolved (C10: evaluate all matching blacklist rules; C11: exact phone
  whitelist match with `84`->`0` normalization; C12: `APPROVE` uses `l1_memory` if present, else
  `l2_model` when scored / `l0_empty`; C13: keep confirmed items in `hidden` tab after `pending`
  so moderators can still `Restore` them).

## M3 completion (real model)

- **`models/current/` populated from `model_file/export_current/`** (`2026-12-16-xlm-roberta-base-v2`,
  permissions `644` for container readability) and calibrated on `data/val_logits.npz` (`toxic`
  T=2.3169, `spam` T=2.5848); `.env` and `backend/.env` switched to `MODEL_BACKEND=torch`.
- **`TorchBackend.predict_logits()` added** so `test_logit_parity_when_model_and_fixture_are_present`
  checks raw logits (fp32 on CPU, `atol=1e-2`) against `logit_parity.json` per `docs/04`.
- **`_host()` in `moderation/rules.py` catches `ValueError`** from `urlparse()` on malformed
  IPv6-like URLs discovered in `test_v1.csv`.
## Compose GPU worker

- **GPU worker is a separate service `worker-gpu` under the `gpu` profile** (docs/02 asks for an NVIDIA device reservation behind a `gpu` profile). Compose profiles cannot add devices to one service, so the default `worker` stays CPU-only and `worker-gpu` reserves one NVIDIA device with `MODEL_DEVICE=auto`. Run only one worker at a time (`docker compose stop worker` before starting `worker-gpu`). The container needs the NVIDIA Container Toolkit on the Docker host.

- **`eval_offline.py` on `test_v1.csv` runs with `--allow-mismatch`** because `test_v1.csv`
  (`split_id`) and `model_meta.json` (`data_split_id`) share the dataset-build identifier
  `v2-unified-balanced-seed42` (per `model_meta.json`, `test_v1` is the official test split).

## Production model export (InfoXLM-base)

- **`models/current/` now holds the InfoXLM-base export** (`2026-12-18-infoxlm-base-v2`, test macro F1 0.9517, valid-only best model) from `dataset-prepare/model_result/export_current_infoxlm-base/`; files are mode 644 and include `val_logits.npz`, `test_logits.npz`, `val_v1.csv`, `test_v1.csv`, parity fixtures and `model_meta.json`.
- **Calibrated on `val_logits.npz` (vi, excluding synthetic/foreign)** with `calibrate.py`: `temperature` toxic `1.7135`, spam `1.9733`; ECE toxic `0.0635 -> 0.0271`, spam `0.082 -> 0.065`; `uncalibrated: false`; `calibration_report.json` written. Notebook raw F1 thresholds (`0.7199`/`0.7627`, skewed by missing labels filled as 0) are kept only as metadata and are not production thresholds.
- **Production thresholds are the calibrated validation thresholds**: toxic `review=0.68, hide=0.91`; spam `hide=0.83`, with `review` clamped from the calibrator's `0.30` to `0.50` to satisfy the policy validation floor in docs/03 (recorded in `calibration_report.json` notes and `QUESTIONS.md`). The clamp lowers spam review recall from ~0.90 to ~0.855; hide precision stays >=0.98.
- **Tenant policy seeding from `model_meta.json` implemented** (`new_tenant_policy()` used by tenant creation and `seed_demo.py`): new tenants receive the calibrated `review`/`hide` thresholds, while `DEFAULT_POLICY` stays the docs/03 fallback when no model meta is available. Existing local demo tenant policy was updated to the calibrated thresholds (policy_version 2).

## M9 — Evaluation, load test, final reports

- **Final model is InfoXLM-base.** Chosen by `compare_models.py` from the unified-dataset runs (best test macro F1 0.9517, then weakest-language macro F1, toxic F1, ROC-AUC, train time) and exported to `models/current/` as `2026-12-18-infoxlm-base-v2`. The older XLM-R report `eval_2026-12-16.md`, benchmark `benchmark_2026-12-17.md`, load test `loadtest_2026-12-18_xlm-roberta.md` and errors `errors_2026-12-16.csv` are kept as the earlier model's history.
- **Eval regenerated for the final model** with `eval_offline.py --split test_v1 --data-dir ../models/current --policy default --allow-mismatch` → `reports/eval_2026-12-18.md/.json`, `errors_2026-12-18.csv` (split-id warning shown in the report header).
- **Benchmark rerun** with the final model on the RTX 3050 Ti Laptop GPU, 512 texts (`reports/benchmark_2026-12-18.md`).
- **Load test rerun** with the final model and the GPU worker at 20/50/100 req/s, 15 s per rate, 180 s drain (`reports/loadtest_2026-12-18.md`).
- **`reports/LIMITATIONS.md` written** from docs/11 plus the final-model, split-id, threshold and load-test findings.
- **`eval_offline.py` report text fixed**: the error-analysis section names the single file `errors_<date>.csv` that the script actually writes. The safety-on-legitimate-criticism section was initially omitted from the Markdown report (the JSON kept the `safety` block).
- **Safety section restored (2026-12-19, Option A)**: `render_markdown()` again emits `## 3. Safety on legitimate criticism`, and later sections are numbered 4–7. With no `neg_legit` or low-rating proxy rows, it states `Not measured on this split` instead of printing a 0% rate; otherwise it prints the basis (proxy labelled as proxy), item count, false-hide/false-review counts and rates with the ≤ 1% false-hide target. `safety_metrics()` now also stores `hidden`/`reviewed` counts; `reports/eval_2026-12-18.md` regenerated from the stored JSON (`headline.safety.items == 0` because `test_v1.csv` has no `rating` or `neg_legit` column). Limitation recorded in `reports/LIMITATIONS.md` and final report §5.2.2.
- **Dedicated safety evaluation on v2 gold set (2026-12-19)**: standalone `backend/scripts/eval_safety_gold.py` evaluates `dataset-prepare/gold_test_neg_toxic/shopshield_safety_eval_v2.csv` offline through the same `clean_text_v1`, contact evidence and `decide()` path (no DB, API, worker or external action). The 300-row set has 150 `vi` and 150 `en` rows, with 60 legitimate criticism items per language. Production policy: vi false-hide 0/60 (0.0%; 95% Wilson CI 0.0–6.0%), false-review 3/60 (5.0%); en false-hide 1/60 (1.7%; 95% CI 0.3–8.9%), false-review 0/60. Default policy: both languages 0/60 false hides and 2/60 false reviews (3.3%). The v2 set reuses held-out rows from `dataset_unified/test.csv` (0 overlap with train/val) rather than a new independent split; with 60 legitimate items per language, NFR-7 ≤ 1% is not statistically confirmed at 95% confidence. Report: `reports/safety_gold_v2_2026-12-19.md`; v1 evaluation artifacts were removed and `split_id` in v2 is `safety-eval-v2`. Limitations updated in `reports/LIMITATIONS.md` and final report §§4.2.1, 5.1.1, 5.2.2.

## Worker throughput optimization (post-loadtest)

- **Explanations are computed with `explain_batch()`**: the worker batches full-text/chunk-mask predictions in one call and all window masks across a batch in another call, preserving the occlusion algorithm, windows, offsets and top-5 output. No spec change.
- **Per-batch DB overhead reduced**: rule specs are preloaded once per tenant per claimed batch; decisions for the batch are persisted through one session with per-event savepoints and one final commit, keeping per-event error isolation and decision semantics.
- No change to worker topology (`docs/02`: one GPU worker), default `BATCH_SIZE`, `EXPLAIN_MAX_BACKLOG`, model, thresholds or policy. Loadtest at 20 req/s now passes the target E2E p95 <= 3000 ms (`reports/loadtest_2026-12-18.md` updated).

## Explanation backlog guard and 2026-12-19 rerun

- **Deployment override `EXPLAIN_MAX_BACKLOG=50`** in `.env` and `backend/.env`; code/spec default remains 200. Profiling on 2026-12-19 identified synchronous occlusion explanation as the dominant worker cost; at 50/100 req/s with default 200 the backlog reached 248/311 and E2E p95 exceeded 3,000 ms (7,144.8/5,917.1 ms). With 50, explanations are skipped when backlog > 50 (advisory only: decisions/accuracy unchanged; some items store `explain=null` under load) and 20/50/100 req/s meet p95 <= 3,000 ms (1,654.7/1,948.6/1,367.0 ms). `EXPLAIN_MAX_BACKLOG=100` was tested and failed at 50 req/s (p95 3,199.2 ms), so 50 was chosen. No architecture/spec/SVG change.
- **New reports:** `reports/benchmark_2026-12-19.md` and `reports/loadtest_2026-12-19.md`; 2026-12-18 benchmark/loadtest kept as history. `final_reports` Chapter 1/4/5 figures/text, `reports/LIMITATIONS.md`, `REPORT_PLAN.md`, `README.md` updated to current numbers; `fig4_3_benchmark_loadtest.png` regenerated from 19 Dec reports.

## Rule matching for plain blacklist patterns (2026-12-20)

- **Plain blacklist patterns now match whole words and honour diacritics.** `Views` gained an accent-preserving `accent_text` view (NFC lowercase, zero-width removal, obfuscation join, repeat collapse, whitespace collapse; no accent folding, de-leet or teen-code mapping). A plain blacklist pattern that contains diacritics (`fold(pattern) != pattern`) is matched with `(?<!\w)…(?!\w)` on `accent_text` only, so `cặc` hides `cặc` and `c.ặ.c` but never `các`. A plain pattern without diacritics is matched with the same boundaries on `norm_text` and `norm_text_compact`, so `cac` still covers accented, unaccented and teen-code spellings. Previously the raw pattern was matched (un-fenced substring) against the folded views, so any pattern typed with diacritics never matched and short patterns matched inside longer words.
- **Deviation from `specs/docs/03` §L1:** the spec says plain blacklist terms are matched on folded text. Matching accented plain patterns on a diacritic-preserving view is a deliberate deviation to avoid accent-folded collisions (`cặc`/`các`, `lồn`/`lớn`, `buồi`/`bưởi`) under `action=hide`; recorded in `QUESTIONS.md`. Plain patterns without diacritics still match the folded text as the spec describes.
- **Regex blacklist rules also search `accent_text`** in addition to `norm_text` and `norm_text_compact`, so a regex can target Vietnamese diacritics. Existing regexes written for the folded text keep working.
- **`whitelist_phrase` now also requires the whole phrase** (`(?<!\w)…(?!\w)`) on `norm_text`; it still folds the pattern, so accented and unaccented whitelist phrases both work.
- No DB schema change, no stored pattern rewriting (the pattern stays as the owner typed it), no change to `clean_text_v1`, model, thresholds, decision logic or pipeline order. Policy screen shows a hint about the matching rule; `backend/data/rules.example.csv` and `scripts/push_rules.py` docs updated. Six regression tests added in `backend/tests/test_pipeline.py` (133 tests pass). Report updated: Chapter 3 §§3.3.1/3.3.4 describe the matching rule; Chapter 4 §4.2.9 drops the old Table 4.7 (code-audit issue list) and renumbers Tables 4.8–4.11 to 4.7–4.10, because a changelog-style list of internal bug fixes does not belong in the deployment chapter; `final_reports/OPEN_ISSUES.md` Appendix B updated.

## Policy screen exposes low-rating guard parameters (2026-12-20)

- The Policy screen now edits all `protect_low_rating` fields (`enabled`, `max_rating` 1..5, `toxic_hide_min` 0.01..1) instead of only the enabled checkbox, and blocks saving invalid values client-side (the API already validated and stored these fields). No backend contract change; one API regression test added for storing the guard parameters and rejecting an out-of-range `toxic_hide_min`.
