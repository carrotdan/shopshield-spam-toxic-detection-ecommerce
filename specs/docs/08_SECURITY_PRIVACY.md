# 08 — Security and privacy (keep it simple, get the basics right)

**Authentication**: argon2id password hashing; JWT HS256 (`JWT_SECRET`), claims `sub, role, tenant_id, exp`. API keys: `ssk_<8-char prefix>_<32-byte urlsafe secret>`; store only `sha256(secret)` and the prefix; compare with `hmac.compare_digest`; show the full key once.
**Authorization**: `require_roles()` dependency per route; **tenant id only from the principal**. Add tests: user of tenant A gets 404 (not 403) for tenant B's event ids; moderator gets 403 on policy PUT; API key of tenant A cannot create events in tenant B channels.
**Secrets at rest**: channel credentials encrypted with Fernet (`SECRETS_KEY`); API responses never include them (return `has_secret: true`). `.env` not committed; provide `.env.example` with placeholders.
**Brute force / abuse**: login throttle (5 failures / 15 min / IP+email → 429); per-key ingestion rate limit; request body size limits (ingestion 64 KB per event, audit upload 10 MB); text field max 5 000 characters on ingestion (truncate the processing copy to 3 000).
**Personal data minimisation**: do not store emails/phones of reviewers. `author_key = HMAC_SHA256(tenant_salt, lower(identifier))` (per-tenant random salt in `tenants`); display name is kept only for the dashboard. Review text is retained `retention_days` (default 90) then set to NULL by the retention loop; decisions/statistics remain.
**Logging**: structured JSON logs; fields are ids, counts, timings, status codes. **Never** log review text, display names, emails, phone numbers, tokens, or secrets. Log a short request id.
**Outbound requests**: fixed timeouts (10 s), no redirects followed to private ranges, SSRF guard when `ALLOW_PRIVATE_URLS=false`; webhooks signed with HMAC-SHA256.
**Dashboard**: strict CORS to `CORS_ORIGINS`; render review text as plain text only (no `dangerouslySetInnerHTML`; highlight by slicing offsets).
**Auditability**: `audit_log` for policy, rules, channels, API keys, users changes and for every moderator action (via `feedback`).
**Data deletion**: `DELETE /v1/events/{id}/content` is **not** provided; tenant-level export/delete can be a script `scripts/export_tenant.py` (P2). Mention Vietnamese data-protection law (Decree 13/2023/ND-CP) in the report only; no legal claims in code.
