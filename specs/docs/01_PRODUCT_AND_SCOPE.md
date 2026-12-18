# 01 — Product and scope

## Product in one paragraph
Shops get spam (phone/Zalo/link stuffing, fake/seeding reviews, copy-paste) and toxic content in product reviews/comments.
ShopShield watches a shop's reviews, hides what is clearly spam/toxic within seconds (reversibly), queues borderline items for a human,
**never hides legitimate harsh criticism automatically**, explains every decision, and learns from moderator corrections.

## Users and roles
| Role | Who | Can |
|---|---|---|
| `admin` | platform operator (the developer) | create tenants and owners, see system/model status, see aggregate stats of all tenants. Cannot read review text of tenants unless impersonation is added later (not in scope). |
| `owner` | shop owner | everything inside own tenant: policy, rules, channels, API keys, users, audit, queue |
| `moderator` | shop staff | review queue actions, decisions log, playground. Cannot change policy/rules/channels/keys/users |

## Operating mode (fixed decision)
**Async, post-publish only.** The store publishes the review immediately; ShopShield picks it up and may hide it afterwards.
There is no "approve before publish" queue. Three decisions:
| Decision | Meaning | External effect |
|---|---|---|
| `APPROVE` | nothing suspicious | none |
| `REVIEW` | uncertain/borderline | **none** (stays visible). Appears in moderator queue |
| `HIDE` | high confidence toxic/spam | `hide` action on the store (reversible). Appears in "Auto-hidden" list for spot-check/undo |
Labels are independent: an item can carry `toxic`, `spam`, both, or none ("normal").
Modes per tenant: `active` (default), `shadow` (decide and log, no external actions), `review_only` (HIDE is downgraded to REVIEW).

## Priorities
**P0 (must exist for the graduation demo):** pipeline L0–L2 + decision table; worker + queue; WooCommerce polling + hide/restore; dashboard (overview, review queue, decisions log, policy & rules, integrations, playground); multi-tenant + 3 roles; offline evaluation report; latency/throughput benchmark.
**P1:** audit mode (CSV report), near-duplicate + burst detection, moderator override memory, explanations (occlusion), feedback export, policy impact preview, generic API channel with outbound webhook.
**P2 / stretch:** semantic-similarity layer, small local LLM resolver for uncertain cases, Prometheus metrics, ONNX/CPU export, Facebook adapter, model versioning UI.
**Cut order if time runs out:** P2 → policy preview/explain → dup/burst → audit. Never cut P0 or the evaluation.

## Non-goals
Payments, orders, a custom storefront, mobile app, SSO, email notifications, auto-retraining/deployment of models, Shopee/TikTok adapters.

## Glossary
- **Event**: one review/comment received from a channel.
- **Channel**: a connection to a store (type `woocommerce`, `generic_api`, `simulator`).
- **Policy**: per-tenant JSON (thresholds, mode, toggles). **Rules**: per-tenant blacklist/whitelist rows.
- **Layer**: one stage of the pipeline; each decision records which layer produced the final severity.
- **Override**: a moderator's explicit correction remembered by `norm_hash` so identical content is not re-flagged/re-hidden wrongly.

## Decision log (fixed; do not revisit)
| # | Decision |
|---|---|
| D1 | Model outputs two independent probabilities `p_toxic`, `p_spam`. "Normal" = neither flagged. (A softmax-4 model is adapted, see docs/04.) |
| D2 | Decisions are `APPROVE/REVIEW/HIDE`. REVIEW never hides. Nothing is ever deleted. |
| D3 | Async only. A synchronous `dry-run` exists for playground/testing (executed by the worker). |
| D4 | **PostgreSQL only** (no Redis/Celery). Queues are Postgres tables claimed with `FOR UPDATE SKIP LOCKED`. |
| D5 | The worker process loads the model in-process and does micro-batching. The API process never loads the model. |
| D6 | Multi-tenant from day one (`tenant_id` on every tenant table). |
| D7 | English UI; English code. |
| D8 | WooCommerce integration through its public REST API with polling. No PHP plugin. |
| D9 | `clean_text_v1` is shared by training and serving. |
| D10 | No external LLM API. An optional local-LLM resolver interface exists but is a no-op by default (P2). |
| D11 | Dashboard auth: email+password → JWT. Ingestion auth: tenant API key. No third-party login. |
| D12 | Retention: review text kept `retention_days` (default 90) then nulled; decisions/stat rows kept. |
