# 05 — Data model and API

Conventions: UUID primary keys (`uuid4`), `timestamptz` everywhere, snake_case, enums as Postgres enums or `text` with CHECK. All tenant tables have `tenant_id` + index starting with `tenant_id`. Migrations via Alembic (one initial migration is fine; later changes are new revisions).

## Tables
| Table | Columns (type) | Notes |
|---|---|---|
| `tenants` | id, name, slug unique, policy jsonb, policy_version int, retention_days int default 90, created_at | |
| `users` | id, tenant_id null (null only for admin), email unique, password_hash, role (`admin`,`owner`,`moderator`), is_active, created_at | argon2 |
| `api_keys` | id, tenant_id, name, key_prefix (8 chars), key_hash (sha256), created_at, last_used_at, revoked_at | full key shown once: `ssk_<prefix>_<secret>` |
| `channels` | id, tenant_id, type (`woocommerce`,`generic_api`,`simulator`), name, config_enc bytea (Fernet JSON), status (`active`,`paused`,`error`), poll_cursor jsonb, last_polled_at, last_error, created_at | secrets never returned by API |
| `events` | id, tenant_id, channel_id, external_id text, product_external_id, product_name, author_display, author_key text null, rating smallint null, text text null (nulled by retention), text_hash, norm_hash, created_at_source, received_at, status (`queued`,`processing`,`done`,`failed`), attempts int, locked_at, locked_by, error, visibility (`visible`,`hidden`) default visible, review_state (`none`,`pending`,`resolved`) default none | **unique(tenant_id, channel_id, external_id)**. Indexes: (status, received_at) partial where status in (`queued`,`processing`); (tenant_id, received_at desc); (tenant_id, review_state, received_at) partial; (tenant_id, author_key, received_at); (tenant_id, text_hash); (tenant_id, norm_hash) |
| `decisions` | id, event_id, tenant_id, decision, labels text[], p_toxic real null, p_spam real null, layer, reasons jsonb, evidence jsonb, thresholds jsonb, explain jsonb null, shadow bool, policy_version int, model_version text, latency_ms int, created_at | index (event_id, created_at desc), (tenant_id, created_at desc), (tenant_id, decision, created_at desc). "Current decision" = newest row per event |
| `actions` | id, tenant_id, event_id, channel_id, type (`hide`,`restore`), status (`pending`,`done`,`failed`), attempts, next_attempt_at, last_error, created_at, done_at | outbox; index (status, next_attempt_at) |
| `feedback` | id, tenant_id, event_id, user_id, action (`keep`,`hide`,`restore`,`confirm`), human_toxic bool null, human_spam bool null, neg_legit bool null, note text null, created_at | export source for retraining |
| `overrides` | id, tenant_id, norm_hash, outcome (`keep`,`hide`), label text null, user_id, created_at | unique(tenant_id, norm_hash) (upsert) |
| `rules` | id, tenant_id, kind (`blacklist`,`whitelist_phone`,`whitelist_domain`,`whitelist_phrase`), pattern, is_regex bool, action (`review`,`hide`) null, label (`toxic`,`spam`) null, enabled bool, created_at | |
| `spam_signatures` | id, tenant_id, event_id, simhash bigint, band0..band3 int, source (`model_hide`,`moderator_confirmed`), created_at, revoked_at null | indexes (tenant_id, bandN) ×4 |
| `audit_jobs` | id, tenant_id, user_id, kind (`audit`,`dryrun`), filename null, status (`queued`,`processing`,`done`,`failed`), total int, processed int, summary jsonb, created_at, finished_at | |
| `audit_items` | id, job_id, row_idx, text, rating null, decision, labels text[], p_toxic, p_spam, layer, reasons jsonb, trace jsonb null | |
| `audit_log` | id, tenant_id null, user_id, action text, entity text, entity_id text, meta jsonb, created_at | policy/rules/channel/key/user changes |
State rules when persisting a decision: `APPROVE` → `review_state=none`; `REVIEW` → `pending`; `HIDE` → `pending` (so auto-hidden items can be spot-checked) and `visibility` becomes `hidden` only after the hide action succeeds.
Retention job (daily): `UPDATE events SET text=NULL WHERE received_at < now() - retention_days`; delete old `audit_items`.

## Policy JSON
Defined in docs/03 §Default policy. `GET/PUT /v1/policy` (owner). PUT validates and increments `policy_version`, writes `audit_log`.

## Auth
- Dashboard: `POST /v1/auth/login` → `{access_token, token_type:"bearer", user:{id,email,role,tenant_id}}`. Header `Authorization: Bearer <jwt>`. JWT claims: `sub`, `role`, `tenant_id`, `exp`. Wrong credentials → 401 generic message; 5 failed logins/15 min/IP+email → 429.
- Ingestion: `Authorization: Bearer ssk_<prefix>_<secret>` (API key). Tenant comes from the key.
- Role matrix is enforced by dependency functions `require_roles(...)`; tenant from principal only.

## Error format (all errors)
```json
{"error":{"code":"validation_error","message":"...","details":{}}}
```
Codes: `unauthorized, forbidden, not_found, validation_error, conflict, rate_limited, internal_error, worker_busy`.

## Endpoints
Pagination: `?limit=50&cursor=<opaque>` returning `{"items":[...],"next_cursor":"..."|null}` ordered by `(received_at desc, id)`.
| Method & path | Auth | Purpose |
|---|---|---|
| `GET /health` | none | `{"status":"ok","db":true}` |
| `POST /v1/auth/login`, `GET /v1/auth/me` | — / JWT | |
| `POST /v1/events` | API key | ingest one event → **202** `{event_id,status:"queued"}`; duplicate `(channel,external_id)` → 200 with existing id |
| `POST /v1/events/batch` | API key | up to 100 events → 202 with per-item results |
| `GET /v1/events` | JWT any role | filters: `decision, label, layer, review_state, visibility, channel_id, product_id, q (text search, ILIKE), from, to` |
| `GET /v1/events/{id}` | JWT | event + current decision + decision history + feedback |
| `GET /v1/queue?tab=review\|hidden` | owner/mod | `review`: decision REVIEW & review_state pending; `hidden`: visibility hidden (unreviewed first) |
| `POST /v1/events/{id}/feedback` | owner/mod | body `{action, human_toxic?, human_spam?, neg_legit?, note?}` — transitions below |
| `POST /v1/queue/bulk` | owner/mod | `{event_ids[≤100], action}` |
| `GET /v1/stats/overview?days=7` | JWT | KPIs + per-day counts by decision |
| `GET /v1/stats/layers?days=7` | JWT | counts by `layer` and decision; `% resolved before model` |
| `GET/PUT /v1/policy` | owner (GET: owner/mod) | |
| `GET/POST/PUT/DELETE /v1/rules` | owner | |
| `GET/POST/PUT/DELETE /v1/channels`, `POST /v1/channels/{id}/test` | owner | test returns `{ok, detail}` |
| `GET/POST/DELETE /v1/api-keys` | owner | POST returns the full key once |
| `GET/POST/PUT/DELETE /v1/users` | owner (own tenant) | roles `owner`/`moderator` only |
| `GET/POST /v1/tenants` | admin | POST creates tenant + first owner |
| `POST /v1/audit` (multipart CSV), `GET /v1/audit/{id}`, `GET /v1/audit/{id}/download` | owner/mod | CSV: required `text`; optional `rating, author, product`; ≤ 20 000 rows, ≤ 10 MB |
| `POST /v1/dry-run` | owner/mod | `{text, rating?}` → creates `audit_jobs(kind=dryrun)`, waits ≤ 8 s for the worker, returns the trace; else 504 `worker_busy` |
| `POST /v1/policy/simulate` | owner | `{policy}` → recomputes last ≤ 2000 decisions from stored scores/evidence with the candidate policy; returns counts by decision and flips (P1) |
| `GET /v1/system/model` | admin/owner | `{backend,version,device,status:"ok"|"degraded",thresholds,max_length}` |

### Feedback transitions
| Current | action | Effect |
|---|---|---|
| REVIEW pending | `keep` | review_state→resolved; upsert `overrides(keep)`; revoke signatures of the event |
| REVIEW pending | `hide` | create `hide` action; review_state→resolved; upsert `overrides(hide,label)`; add `spam_signatures(moderator_confirmed)` if label spam |
| hidden (auto) | `restore` | create `restore` action; review_state→resolved; upsert `overrides(keep)`; revoke signatures |
| hidden (auto) | `confirm` | review_state→resolved; upsert `overrides(hide,label)`; add/promote signature to `moderator_confirmed` |
Invalid combinations → 409. Every call inserts a `feedback` row (with optional human labels).

### Ingest request / event detail examples
```json
POST /v1/events
{"channel":"<channel_id|null>","external_id":"rev_123","product":{"id":"22","name":"Case A"},
 "author":{"display_name":"Lan","id":"u_77"},"rating":1,"text":"...","created_at":"2026-01-02T03:04:05Z"}
```
`author.id` (or email) is HMAC-hashed into `author_key` and never stored raw. If `channel` is null the tenant's default `generic_api` channel is used (auto-created).
```json
GET /v1/events/{id} → {"id":"...","product":{"id":"22","name":"Case A"},"author_display":"Lan","rating":1,"text":"...",
 "visibility":"hidden","review_state":"pending",
 "decision":{"decision":"HIDE","labels":["spam"],"p_toxic":0.02,"p_spam":0.97,"layer":"l2_model",
   "reasons":[{"code":"model_spam","label":"spam","severity":"HIDE","detail":"p=0.970>=0.85"},{"code":"contact_phone","label":"spam","severity":"APPROVE","detail":"phone"}],
   "explain":[{"start":12,"end":22,"word":"0901234567","label":"spam","drop":0.41}],
   "policy_version":3,"model_version":"...","latency_ms":41,"created_at":"..."}}
```
Rate limit: per API key token bucket, default 100 req/s burst 200 (in-memory, single API process; document the limitation) → 429 with `Retry-After`.
