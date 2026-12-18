# 07 — Dashboard (React + Vite + TypeScript + Tailwind)

English UI. Clean, dense, product-like (think a trust & safety console), not a student demo: consistent spacing, one accent colour, clear empty/loading/error states.
Data fetching with TanStack Query; token kept in memory + `sessionStorage`; a 401 response logs out. Routes are role-gated (hide nav items the role cannot use; the API enforces anyway).

## Routes
| Route | Roles | Screen |
|---|---|---|
| `/login` | — | email + password, error banner |
| `/` | all | Overview |
| `/queue` | owner, moderator | Review queue (tabs: **Needs review**, **Auto-hidden**) |
| `/events` | all | Decisions log |
| `/policy` | owner (moderator read-only) | Policy & rules |
| `/audit` | owner, moderator | Audit (CSV scan) |
| `/playground` | owner, moderator | Try it |
| `/integrations` | owner | Channels, API keys |
| `/team` | owner | Users (admin: Tenants) |
| `/system` | admin, owner | Model status |

## Screens
**Overview** — KPI cards (last 7 days): events processed, auto-hidden, needs review, median decision latency (use `decisions.latency_ms`), % resolved before the model. Charts (recharts): stacked bars per day by decision; horizontal bar "Resolved by layer" (from `/v1/stats/layers`); top reason codes. Banner if failed actions or model `degraded`.

**Review queue** — list (virtualization not required) with: product name, author, rating stars, text preview (2 lines), label chips (`Toxic`, `Spam`), decision chip, age. Row click opens a right-side **detail drawer**: full text with explanation highlights (word spans from `decision.explain`, tooltip "influenced score"), score bars for toxic/spam with the thresholds drawn as ticks (review/hide), reasons list rendered from `reasons` using friendly text per code, product/author/channel info, decision history.
Actions: `Keep visible` (K), `Hide` (H), for hidden items `Restore` (R) and `Confirm hide` (C). Optional checkboxes before submitting: `Toxic`, `Spam`, `Legit negative review` (maps to `human_toxic/human_spam/neg_legit`). Bulk select + bulk action. After an action the item leaves the list (optimistic update, rollback on error). Keyboard: `J/K` or arrows to move, shortcuts above.
Copy: HIDE chip tooltip "Hidden on the store. Reversible."; REVIEW chip tooltip "Visible on the store until you decide."

**Decisions log** — table with filters (decision, label, layer, channel, product, date range, text search), pagination via cursor, CSV export of the current filter (client-side from loaded pages, ≤ 5 000 rows).

**Policy & rules** — 
- Mode selector: `Active`, `Shadow (log only)`, `Review only (never auto-hide)` with one-line explanations.
- Per label (Toxic / Spam): two sliders `Send to review at ≥` and `Auto-hide at ≥` (range 0.50–0.999, review < hide enforced), with text "Higher = fewer false hides, more misses". Toggles: contact-info evidence, near-duplicate, burst (max items / window minutes), protect low-rated reviews (max rating, min toxic score to auto-hide).
- **Impact preview** (P1): "Preview impact" calls `/v1/policy/simulate` and shows how many of the last N decisions would change (APPROVE→REVIEW, REVIEW→HIDE, …) before saving.
- Rules table: add/edit/delete blacklist (term or regex, action review/hide, label) and whitelist (phone, domain, phrase). Validation errors from the API shown inline.

**Audit** — upload CSV (drag & drop), progress bar polling `/v1/audit/{id}`, then report: totals by decision/label/layer, top 20 flagged examples, "Estimated manual review time saved" = `auto_resolved × MANUAL_SECONDS_PER_ITEM` with an visible note "assumption: 10 s per item (editable)". Download results CSV.

**Playground** — textarea + rating select → `/v1/dry-run` → shows the **pipeline trace** as a vertical stepper: L0 views (model_text vs norm_text), L1 evidence, L1.5 matches, L2 scores with thresholds, final decision with reasons. This is the main demo/debug screen.

**Integrations** — channels list with status chips and last polled time; create/edit form for WooCommerce (base URL, consumer key, consumer secret, poll interval) with **Test connection**; generic API channel shows webhook URL/secret fields; API keys table (create → modal showing key once with copy button; revoke).

**Team** — users table, invite (email, role, temporary password) for owners; admins see Tenants (create tenant + first owner).

**System** — model name/version/device/status, thresholds, queue depth, failed actions count.

## Implementation rules
- One `api.ts` client wrapper (base URL from `VITE_API_URL`, injects token, parses the error envelope). Types in `types.ts` mirror docs/05.
- No global state library. No UI kit; small local components (`Button`, `Chip`, `Card`, `Drawer`, `Table`, `Slider`).
- Every list/table has loading skeleton, empty state text, and error state with retry.
- Accessibility basics: labels on inputs, focus ring, contrast; keyboard operable queue.
- Build must pass `npm run build` and `npm run typecheck`. Tests: only a smoke test that renders the router (optional).
