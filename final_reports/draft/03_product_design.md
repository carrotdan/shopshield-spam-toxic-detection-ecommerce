# Chapter 3. Product Design and Development

This chapter presents the design and implementation of ShopShield AI, an automated moderation service for product reviews and comments on Vietnamese e-commerce stores. The chapter describes the system architecture, the database design, the moderation pipeline and decision logic, the application programming interface (API), and the dashboard interface. It also covers the technologies used and the scope of the Minimum Viable Product (MVP). It then explains how the training data were built and how the final classification model was selected. Missing items are marked **[TO BE ADDED]**.

## 3.1. System Architecture

### 3.1.1. Architectural goals

The architecture is shaped by five practical requirements of online review moderation.

1. **Moderation happens after publication.** A customer review appears on the store immediately; the store does not wait for approval. ShopShield receives the review, decides what to do with it, and can hide it afterwards. There is no approval step before publication.
2. **Every external action is reversible.** The system never deletes or edits content on the store. Its only external actions are *hide* and *restore*, so a wrong decision can always be corrected.
3. **One database serves as both the data store and the work queue.** PostgreSQL 16 keeps all system state and also holds the queue of pending work. This avoids operating an additional message broker or task queue such as Redis and Celery, which reduces the number of services that a small shop has to run.
4. **The machine learning model is isolated from the web API.** The API process handles requests and never loads the model. A separate worker process loads the model and runs inference. A slow model therefore cannot block API responses, and the API can run on a machine without a GPU.
5. **Multi-tenancy is built in from the beginning.** Every table that stores tenant data includes a tenant identifier. The tenant is always taken from the authenticated user or API key, never from the request body. This rule prevents one shop from reading or changing another shop's data.

These five goals determine the component boundaries and the failure handling described in the rest of this section.

### 3.1.2. Components and data flow

The system separates request handling, moderation work and storage into distinct components. Figure 3.1 shows how they are connected, and Table 3.1 summarises the responsibility of each component.

![Figure 3.1. System architecture of ShopShield AI](figures/architecture_diagram.png)

*Figure 3.1. System architecture of ShopShield AI.*

*Table 3.1. Components of the system and their responsibilities.*

| Component | Main responsibility | Notes |
|---|---|---|
| Store or channel | Provides reviews from WooCommerce, a generic API, or a simulator channel. | The worker polls WooCommerce; generic API and simulator clients send events to the API with an API key. |
| Dashboard | Interface for shop owners and moderators; nine screens plus a login page. | React single-page application; authenticates to the API with a JSON Web Token (JWT). |
| API process | Authentication, event ingestion, configuration of policy, rules, channels, API keys, users and tenants, queue actions, statistics, audit jobs and dry-run requests. | Does not load the machine learning model. Uses FastAPI with synchronous database access. |
| PostgreSQL 16 | Source of truth and work queue: events, decisions, external actions, configuration, audit records and moderator feedback. | Workers claim rows with row-level locking, so two workers never process the same row. |
| Worker process | Runs five asynchronous loops: the moderation pipeline, audit and dry-run jobs, channel polling, external actions, and data retention. | Loads the model once; performs database work in a thread pool and HTTP calls asynchronously. |
| Classification model | InfoXLM-base with a two-label output head for toxic and spam, and calibrated probabilities. | Loaded once and warmed up; runs on a graphics processing unit (GPU) through CUDA, an interface for NVIDIA GPUs, or on a CPU; one inference at a time per worker. |

The system has five main data flows.

- **Ingestion.** A store sends events to the ingestion API, one at a time or in a batch of up to 100. Separately, the worker's polling loop fetches new reviews from a connected WooCommerce store. Both paths store the review as an event with the status *queued*. Duplicate delivery of the same review is ignored through a unique key formed by the tenant, the channel and the store's review identifier.
- **Moderation.** The pipeline loop claims a batch of queued events and runs them through the layers in Section 3.3: normalisation, memory checks, rules, near-duplicate and burst checks, and the model. A pure decision function combines the signals and produces one of three decisions: approve, review or hide. The result is saved in one database transaction. The transaction inserts a decision record, updates the event status and review state, and adds a fingerprint for a hide decision in non-shadow mode. It also queues a hide action when the decision is hide in active mode on a store channel.
- **External action.** The actions loop takes due rows from an outbox table, calls the channel adapter, and retries with increasing delays if the store is unavailable. The event becomes *hidden* only after the hide action succeeds on the store, and it becomes *visible* again only after the restore action succeeds.
- **Human review.** The dashboard reads the review queue, and moderators send one of four actions: keep, hide, restore or confirm. Each action updates the review state, stores a feedback record, saves or updates a moderator override, and creates or cancels an external action when needed.
- **Auxiliary work.** The jobs loop runs dry-run requests from the playground and CSV (comma-separated values) audit jobs with the same moderation logic as the pipeline. The retention loop removes review text that is older than the tenant's retention period, 90 days by default, and deletes old audit items. Decision records and statistics are kept.

Figure 3.2 shows how these responsibilities map to modules inside the API and worker processes. Figure 3.3 then traces one moderation request and one moderator decision across the processes and stores.

![Figure 3.2. Backend and worker components](figures/backend_components.png)

*Figure 3.2. Backend and worker components, their modules and their shared database.*

![Figure 3.3. Moderation and review sequence](figures/moderation_sequence.png)

*Figure 3.3. Sequence of messages for ingestion, moderation, external actions and moderator feedback.*

Taken together, the five flows keep the API thin and leave all heavy work to the worker, so a slow model does not delay ingestion.

### 3.1.3. Queue mechanics and failure handling

The queue is built directly on the events table, so there is no separate queue service to deploy or monitor. A worker claims a batch of events with one atomic database statement. The statement selects the oldest eligible rows and locks them with the *skip locked* option. Eligible rows are either new events waiting in the queue or events left in the processing state for more than two minutes. Locking the selected rows and marking them as processing happen in the same statement. The skip-locked option lets another worker pass over rows that are already locked and claim the next available rows instead of waiting. As a result, several workers can run at the same time without processing the same event twice.

After a batch is claimed, the worker processes each event and writes the outcome. The design handles failures as follows.

- **Worker crash.** An event that was claimed but not finished stays in the processing state. After two minutes, another worker can claim it again. Every step is idempotent: duplicate events are rejected by the unique key, and hiding or restoring a review on the store can be repeated safely.
- **Error on one event.** A failure while building, deciding or saving one event does not stop the rest of the batch. The event is tried at most three times; after the third failed attempt it becomes *failed* and the error is recorded. The type of error is written to the log with the event identifier, never the review text.
- **Model unavailable.** When no model backend is loaded, the worker runs in degraded mode; the system status endpoint reports *degraded* when the model files are missing or incomplete. A model call that fails also leaves the surviving events in that batch without model scores. The rules layer can still send an item with phone or URL evidence to review when contact information is enabled, and the decision records that the model was unavailable. The worker keeps running.
- **Store unavailable.** External actions are retried with exponential backoff. After retryable failures the delay is 30 seconds, 2 minutes, 10 minutes and 1 hour; a fifth failed attempt marks the action as failed, and a non-retryable error fails at once. The dashboard shows a warning banner with the number of failed actions.
- **API and worker separation.** The two processes communicate only through PostgreSQL. The API therefore remains responsive while the worker is using the GPU.

Figure 3.4 brings the event queue, the action outbox and the channel health rules together. It also shows how a model error affects the surviving events in a batch.

![Figure 3.4. Queue, retry and failure flow](figures/queue_failure_flow.png)

*Figure 3.4. Queue, retry and failure flow for events, external actions and store channels.*

These rules make the queue safe to retry: a crash or a store outage does not lose an event or apply a hide action twice.

### 3.1.4. Performance design

Several design choices keep latency and compute cost low.

- **Cheap checks come first.** Empty text, moderator overrides, exact-text cache hits and blacklist hide rules can finish an event before the model is called. These checks are fast and short-circuit the rest of the pipeline.
- **Batched inference.** Texts that reach the model are sorted by token length and processed in sub-batches of 16 by default. Dynamic padding keeps each sub-batch only as long as its longest text, which reduces wasted computation. Inference runs without gradient tracking, uses half precision on CUDA, and the model is warmed up at startup. If a sub-batch runs out of GPU memory, its size is halved once and the step is retried.
- **Exact-text cache.** When the same text appears again within seven days, with the same policy version and model version, the previous non-shadow decision is reused. The cache is checked only when a model backend is loaded.
- **Explanations only when needed.** Word-occlusion explanations are computed only for items that receive a review or hide decision. They are skipped when the explanation backlog exceeds a configurable limit, 200 items by default, so explanations never slow down the main moderation path during a burst.
- **Lightweight ingestion.** The ingestion endpoint only inserts the event and returns the event identifier with the status *queued*. All heavy work happens asynchronously in the worker.

The savings come from avoiding model calls and repeated work, not from making the model itself faster.

### 3.1.5. Deployment design

The system is deployed with Docker Compose. The base stack contains three services: the PostgreSQL database, the FastAPI API and the worker. A fourth service serves the built dashboard and is enabled in the production profile. The default worker runs on CPU. A separate GPU worker service is provided under an optional profile; it uses the same image and command, requests one NVIDIA device, and selects the GPU automatically. Only one worker runs at a time so that the model is loaded once. GPU access inside Docker requires the NVIDIA Container Toolkit on the host machine.

Figure 3.5 shows the Compose services, the database and model volumes, and the link to the separate demo stack.

![Figure 3.5. Deployment view of the Docker Compose stacks](figures/deployment_diagram.png)

*Figure 3.5. Deployment view of the ShopShield stack and the WooCommerce demo stack on one host.*

The demo store is a separate Compose stack with MariaDB 11, WordPress with PHP 8.2 and WooCommerce. It runs on a local port and gives the system a real WooCommerce store to poll and modify. The whole system runs on one local machine for demonstration, and it can be exposed through a tunnel if remote access is needed. No cloud infrastructure is part of the current deployment. The verification of the GPU worker and the deployment environment is reported in Chapter 4. **[TO BE ADDED: deployment environment details if they differ from the evaluation machine described in Chapter 4.]**

## 3.2. Database Design

### 3.2.1. Design conventions

The database schema contains 14 tables and follows a small set of conventions.

- Primary keys are universally unique identifiers, and all timestamps include the time zone.
- Names use lower-case words separated by underscores. Enumerated values are stored as text with check constraints instead of database-specific enum types.
- Every table that stores tenant data has a tenant identifier. Indexes support the common queries, including tenant-filtered lists, queue claiming and lookup by identifier.
- Tenant data that other tables refer to is never hard-deleted. Users are deactivated, API keys are revoked, and review text is cleared by the retention process.

These conventions keep tenant isolation and decision history consistent across all 14 tables.

### 3.2.2. Entity–relationship diagram

The schema separates configuration, core moderation data, memory and audit data. Figure 3.6 shows the 14 tables with their key columns and relationships. Table 3.2 groups the tables by purpose and lists their main constraints.

![Figure 3.6. Entity–relationship diagram (14 tables)](figures/erd.png)

*Figure 3.6. Entity–relationship diagram of ShopShield AI (key columns only).*

*Table 3.2. Database tables grouped by purpose.*

| Group | Table | Purpose | Key constraints and notes |
|---|---|---|---|
| Configuration | Tenants | Stores each shop's record and policy. | Unique slug; policy stored as JSON; policy version; retention period of 90 days by default; a per-tenant salt for hashing reviewer identifiers. |
| Configuration | Users | Dashboard accounts. | Unique email; roles are administrator, owner and moderator; an administrator has no tenant. |
| Configuration | API keys | Keys used to ingest events. | Only a hash and an 8-character prefix are stored; revocation timestamp; the full key is shown once. |
| Configuration | Channels | Connections to stores. | Type is WooCommerce, generic API or simulator; encrypted credentials; polling cursor; status. |
| Configuration | Rules | Tenant blacklist and whitelist entries. | Kind is blacklist, whitelisted phone, whitelisted domain or whitelisted phrase; action, label, regular-expression flag and enabled flag. |
| Core | Events | One review or comment received from a channel; this table is also the queue. | Unique tenant, channel and external identifier; status, attempts, lock columns, error code, visibility and review state; partial indexes for the queue and pending reviews. |
| Core | Decisions | History of decisions; the newest row for an event is its current decision. | Decision, labels, probability for toxic and spam, layer, reasons, evidence, thresholds, explanation, shadow flag, policy version, model version and latency. |
| Core | Actions | Outbox of hide and restore actions. | Status is pending, done or failed; attempts, next attempt time and last error; index on status and next attempt time. |
| Core | Feedback | Every moderator action. | Actions are keep, hide, restore and confirm; optional human labels for toxic, spam and legitimate negative review; source for retraining data export. |
| Memory | Overrides | Moderator correction remembered for an exact normalised text. | Unique tenant and normalised-text hash; outcome is keep or hide; optional label. |
| Memory | Spam signatures | Near-duplicate fingerprints of hidden reviews. | 64-bit SimHash value and four 16-bit bands; source is an automatic hide or moderator confirmation; revocation timestamp; an index for each band. |
| Audit | Audit jobs | CSV audit and dry-run jobs. | Kind is audit or dry-run; progress counters; summary stored as JSON. |
| Audit | Audit items | One processed row of an audit job. | Stores text, decision, scores, labels, layer, reasons and the full processing trace. |
| Audit | Audit log | Administrative change audit trail. | Action, entity type and identifier, metadata; tenant may be empty for administrator actions. |

The core tables carry the moderation state, while the memory and audit tables support repeated decisions and later review.

### 3.2.3. State rules and retention

The event lifecycle combines stored fields on the event row with its decision history.

- **Decision and state.** An approve decision sets the review state to *none*. Review and hide decisions set it to *pending*, so that automatically hidden items can be spot-checked. A moderator keep, hide, restore or confirm action sets it to *resolved*. Visibility changes only after the external action succeeds: hide sets it to *hidden*, and restore sets it to *visible*.
- **Current decision.** The events table has no mutable decision column. The current decision is the newest row in the decisions table for that event. Keeping every decision as a separate row preserves history and makes it possible to preview policy changes and to audit past behaviour.
- **Retention.** A daily worker loop clears the review text of events older than the tenant's retention period and deletes old audit items. Decisions and statistics remain for reporting.
- **Tenant isolation.** Every API query filters by the tenant taken from the authenticated principal. A user from one tenant who requests an identifier belonging to another tenant receives a not-found response, so the existence of other tenants' records is not revealed.

Figure 3.7 shows the event, review and action states together with the transitions that moderators trigger.

![Figure 3.7. Event, review and action lifecycles](figures/lifecycle_states.png)

*Figure 3.7. Event, review and action lifecycles, including moderator overrides and retry paths.*

Because history is kept in separate rows, a policy change never rewrites a past decision.

## 3.3. Functional Design

### 3.3.1. Decisions, labels and operating modes

The system produces one of three decisions for every review. Table 3.3 explains each decision and its effect.

*Table 3.3. Decisions and their external effects.*

| Decision | Meaning | External effect |
|---|---|---|
| Approve | The review shows no suspicious sign. | None. |
| Review | The review is uncertain or borderline. | None: the review stays visible and enters the moderator queue. |
| Hide | The review is toxic or spam with high confidence. | In active mode on a store channel, one reversible hide action; the item appears in the auto-hidden list for spot-checking. |

The two labels, toxic and spam, are independent. A review may carry toxic only, spam only, both labels or neither label. Each tenant also chooses an operating mode. In *active* mode, a hide decision creates a hide action on the store. In *shadow* mode, decisions are stored with a shadow flag and no external action is taken, which lets a shop observe the system before letting it act. In *review-only* mode, no hide action is created; the decision function turns every hide decision it evaluates into review and records that review-only mode caused the change. The modes give a shop control over how much the system acts before it changes the store.

### 3.3.2. Moderation pipeline

The moderation pipeline uses four layer identifiers: L0, L1, L1.5 and L2. Table 3.4 summarises what each layer does and what it produces. Memory checks from L1.5 (moderator overrides and the exact-text cache) run after L0 and before L1, so they can short-circuit rules and model calls. Rules run in L1, then near-duplicate and burst checks in L1.5, then the model in L2.

*Table 3.4. Moderation layers and their outputs.*

| Layer | What it does | Output |
|---|---|---|
| L0 Normalisation | Cleans the raw text and builds separate text views for the model and the rules. | Model text, rule text, hashes and an empty-text flag. |
| L1 Rules | Finds phone numbers, URLs and keywords, then applies tenant blacklists and whitelists. | Evidence flags and rule signals; a blacklist hide stops the pipeline. |
| L1.5 Memory, duplicate and burst | Memory checks run after L0; near-duplicate fingerprints and author bursts run after L1. | Memory decisions, near-duplicate signals and burst signals. |
| L2 Model | Scores the text with InfoXLM-base and converts raw scores to calibrated probabilities. | Calibrated probabilities and model signals for toxic and spam. |

Figure 3.8 summarises the full decision flow, including the early exits and the evidence adjustments described below.

![Figure 3.8. Moderation pipeline and decision flow](figures/pipeline_flow.png)

*Figure 3.8. Moderation pipeline from event claim to final decision, with early exits and guards.*

The checks run in the order given above, and an early short-circuit can stop the pipeline. The cleaning function in L0 strips HTML, applies Unicode NFKC normalisation, removes zero-width characters, normalises whitespace, limits repeated punctuation and caps the model text at 3,000 characters. The same cleaning function is used for training and for serving. The separate rule text also folds Vietnamese diacritics, joins obfuscated letters, maps digit-for-letter substitutions inside tokens, collapses repeated characters and expands common Vietnamese teen-code words. A second rule view keeps Vietnamese diacritics so that plain blacklist terms typed with diacritics match exactly: a pattern written with diacritics is matched against that accented view, so the term cặc does not match các, while a pattern written without diacritics is matched against the folded views and therefore covers accented, unaccented and teen-code spellings. Plain patterns match whole words or phrases, never part of a longer word.

Near-duplicate signatures use a 64-bit SimHash value over character 5-grams, as described in Section 2.4.9. The value is kept in four 16-bit bands. Short texts with fewer than 20 characters or fewer than 5 words get no signature. A lookup matches an unrevoked signature from the same tenant that is at most 30 days old, shares at least one band and has a Hamming distance of at most 3. A match adds a near-duplicate review signal for spam. A hide decision in non-shadow mode adds a signature marked as an automatic hide. A moderator hide or confirm adds or promotes a moderator-confirmed signature, and keep or restore revokes the event's signatures.

Burst counting runs after the near-duplicate lookup when enabled and the event has an author key. It counts events from the same author in the tenant within the window, including the current event. At the configured maximum (3 events in 10 minutes by default) it adds a review signal for spam.

Layer L2 scores each remaining text with a maximum input length of 256 tokens. Calibration uses fitted temperatures of 1.7135 for toxic and 1.9733 for spam. With these layers, cheap checks can resolve an item before the model runs, and each stage leaves a trace in the decision.

### 3.3.3. Decision algorithm

The decision function is pure: it has no database access and does not call the model. It receives the text, the rating, the layer signals, the scores and the tenant policy. It returns a decision, a set of labels, reason codes and the layer that produced the final severity. The purity makes the logic easy to verify with table-driven golden cases; the current suite contains 18 cases. The algorithm works in five steps.

1. **Empty text.** An empty review is approved immediately with layer L0, and no model call is made.
2. **Threshold comparison.** For each label, a calibrated probability at or above the hide threshold produces a hide signal, and a probability at or above the review threshold produces a review signal. The thresholds come from the tenant policy and are first adjusted by evidence. A phone number or URL that is not whitelisted lowers the spam review threshold by 0.30 and the spam hide threshold by 0.10. A soft toxic lexicon hit lowers the toxic review threshold by 0.30. The review threshold never falls below 0.20, and the hide threshold never falls below 0.80. If the adjusted hide threshold is not above the review threshold, it becomes the review threshold plus 0.05, capped at 0.999. Table 3.5 lists these adjustments.
3. **Combination rules.** A burst signal upgrades the decision to hide when the spam severity is already at least review. A near-duplicate signal upgrades the decision to hide when the neighbour was confirmed by a moderator, or when the spam severity is already at least review.
4. **Downgrade guards.** The low-rating guard applies when the guard is enabled, the rating is at most 2, and the hide decision comes only from the model's toxic signal. When the toxic probability is also below the minimum (0.99 by default), the decision becomes review. This guard protects legitimate but harsh criticism from being hidden automatically. In review-only mode, the decision function turns every hide decision it evaluates into review, and no hide action is created.
5. **Final decision.** The final decision is the highest severity among all signals. The output labels are the labels of the signals that are not approve. The deciding layer is the first layer with the highest severity, in the order memory, rules, duplicate and burst, model.

*Table 3.5. Evidence-based threshold adjustments.*

| Evidence | Effect before comparison | Minimum review threshold | Minimum hide threshold |
|---|---|---|---|
| Phone or URL, not whitelisted | Spam review −0.30; spam hide −0.10 | 0.20 | 0.80 |
| Soft toxic lexicon hit | Toxic review −0.30 | 0.20 | 0.80 |

Every decision stores its reasons, consisting of a code, a label, a severity and a detail; the evidence flags; the thresholds used; the model and policy versions; and the processing latency. The reasons shown in the interface form a closed set: empty text, moderator override, exact-duplicate cache hit, blacklist hit, phone contact, URL contact, contact keyword, whitelist exemption, soft toxic lexicon hit, near-duplicate, burst, toxic model signal, spam model signal, the low-rating guard, review-only mode and model unavailability. The closed set keeps the reasons stable for the interface and for stored decisions.

### 3.3.4. Tenant policy and rules

Each tenant has a policy stored as a JSON document, a structured text format. Table 3.6 lists the default values.

*Table 3.6. Base default tenant policy values.*

| Policy item | Default value | Meaning |
|---|---|---|
| Version | 1 | Incremented on every save. |
| Mode | active | Active, shadow or review-only, as described in Section 3.3.1. |
| Toxic thresholds | review 0.60, hide 0.95 | Probability thresholds for the toxic label. |
| Spam thresholds | review 0.60, hide 0.95 | Probability thresholds for the spam label. |
| Contact information | enabled | Enables phone, URL and keyword evidence. |
| Low-rating protection | enabled, maximum rating 2, minimum toxic probability 0.99 | The low-rating guard. |
| Near-duplicate detection | enabled | Enables the SimHash lookup. |
| Burst detection | enabled, 3 or more events in 10 minutes (including the current event) | Burst trigger. |

These values are the base defaults used when calibrated model metadata is unavailable and for the offline evaluation in Chapter 4. When a new tenant is created with the calibrated model available, its initial thresholds are seeded from the calibrated model thresholds instead: toxic review 0.68 and hide 0.91, spam review 0.50 and hide 0.83. Policy validation requires the review threshold to be at least 0.50, the hide threshold to be greater than the review threshold, and the hide threshold to be at most 0.999. This validation minimum is separate from the runtime floors after evidence adjustment in Section 3.3.3: an adjusted review threshold is never below 0.20 and an adjusted hide threshold is never below 0.80. Saving a policy increments its version. New decisions store that version, and the change is written to the audit log. Thresholds are configuration and are never hard-coded in the decision logic; only the evidence-adjustment constants are fixed. Tenant rules are stored separately and cover blacklist terms, either plain text or validated regular expressions, and whitelists for phone numbers, domains and phrases. Plain blacklist terms match whole words or phrases, diacritics typed in a plain pattern are significant, and a plain pattern written without diacritics matches accented and unaccented spellings; regular expressions are matched against both the folded and the accented rule text. A whitelist removes contact evidence only; it never suppresses model scores or blacklist hits. Separating policy from rules lets an owner change strictness and exceptions without a code change.

### 3.3.5. API design

The API follows representational state transfer (REST) conventions: each resource has a URL, and standard HTTP methods read or change it. Errors use one response envelope with an error code, a message and optional details. Lists use cursor pagination, ordered by received time and then identifier. Authentication depends on the caller. Dashboard users sign in and receive a JWT, which is sent as a bearer token. Stores that send events use a tenant API key made of a prefix and a secret. In both cases the tenant is taken from the credential, never from the request body. Table 3.7 groups the main endpoints.

*Table 3.7. Main API endpoint groups.*

| Group | Endpoints | Authentication | Purpose |
|---|---|---|---|
| Health and authentication | GET /health, POST /auth/login, GET /auth/me | None or JWT | Health check, login and current user. |
| Ingestion | POST /events (202), POST /events/batch (up to 100) | API key | Ingest events; a duplicate channel and external identifier returns the existing event. |
| Events and queue | GET /events, GET /events/{id}, GET /queue | JWT | Filtered event lists, detail with decision history and explanations, and moderator queues for *needs review* and *auto-hidden*. |
| Feedback | POST /events/{id}/feedback, POST /queue/bulk | Owner or moderator | Keep, hide, restore and confirm transitions; bulk actions for up to 100 identifiers. |
| Statistics | GET /stats/overview, GET /stats/layers | JWT | Key indicators and per-day counts; counts by layer and the share resolved before the model. |
| Policy and rules | GET and PUT /policy, POST /policy/simulate, GET, POST, PUT and DELETE /rules | Owner for policy changes, simulation and rules; owner or moderator for reading the policy | Policy editing, impact preview on the last 2,000 decisions, and rule management. |
| Channels and keys | GET, POST, PUT and DELETE /channels, POST /channels/{id}/test, GET, POST and DELETE /api-keys | Owner | Channel management, connection test and API key lifecycle. |
| Users and tenants | GET, POST, PUT and DELETE /users, GET and POST /tenants | Owner for users; administrator for tenants | Team management; tenant creation together with a first owner. |
| Audit and dry-run | POST /audit, GET /audit/{id}, GET /audit/{id}/download, POST /dry-run | Owner or moderator | CSV upload of at most 20,000 rows and 10 MB, progress and report, and a synchronous playground trace that waits up to 8 seconds or returns 504 when the worker is busy. |
| System | GET /system/model | Owner or administrator | Backend type, model version, device, status ok or degraded, thresholds, queue depth and failed actions. |

The endpoint groups keep authentication close to the resource: store channels use API keys, while dashboard actions require a user token.

Feedback transitions are enforced by the API, and an invalid combination returns 409. Table 3.8 lists the allowed transitions.

*Table 3.8. Feedback state transitions.*

| Current state | Action | Effect |
|---|---|---|
| Pending review (decision review) | Keep | Marks the review resolved, saves a keep override and revokes related signatures. |
| Pending review (decision review) | Hide | Queues a hide action, marks the review resolved, saves a hide override with the label, and adds or promotes a moderator-confirmed signature. Visibility stays visible until the hide action succeeds. |
| Hidden on the store | Restore | Queues a restore action, marks the review resolved, saves a keep override and revokes related signatures. Visibility stays hidden until the restore action succeeds. |
| Hidden on the store | Confirm | Marks the review resolved, saves a hide override with the label, and adds or promotes a moderator-confirmed signature. |

Keep and hide are accepted only while the review is pending and the current decision is review. Restore and confirm are accepted for any item whose visibility is hidden, whether the review is still pending or already resolved. The API sets the review state to resolved at once, while visibility changes only when the action loop succeeds on the store.

Before executing a hide action, the actions loop reads the overrides again. If a moderator has kept the same item in the meantime, the pending hide becomes *done* with the note that a moderator kept the item, and the review stays visible. This re-check closes the gap between a moderator decision and an action that is already queued.

### 3.3.6. Channel integrations

Channel integrations use an adapter interface, so the moderation core never imports a concrete store adapter. Three adapters are implemented.

- **WooCommerce.** The worker polls the WooCommerce reviews endpoint every 15 seconds by default, using an *after* cursor with a 60-second overlap. Duplicate deliveries are removed by the unique key. Reviews arrive as HTML and are cleaned by the shared cleaning function. Reviewer email addresses are hashed immediately into an author key and are never stored. Hiding sets the review status to *hold* through the WooCommerce REST API; restoring sets it back to *approved*. The adapter never uses the trash operation or a delete request. Channel credentials are encrypted with Fernet, a symmetric encryption scheme.
- **Generic API.** Any platform can send events to the ingestion endpoint. For external actions, ShopShield calls a webhook configured by the tenant. The request body contains the event identifier, the store's external identifier, the action and the decision time. It is signed with an HMAC-SHA256 signature in a dedicated request header. This keyed hash lets the receiver verify the sender.
- **Simulator.** The simulator channel is used for demonstrations and tests. It does not poll a store and never creates external actions: decisions are recorded, and hide or restore requests return as skipped. A separate simulation script sends events to the ingestion endpoint at a fixed rate from a CSV file or from built-in sample texts, and can send them to a simulator channel so the pipeline runs without store actions.

The demo store is a self-hosted WordPress and WooCommerce installation. Seeding reviews into it produces the complete flow from a new review on the storefront to a hidden review after the worker's decision. The adapter boundary keeps store-specific API calls out of the moderation core.

### 3.3.7. Security and privacy design

Security and privacy requirements are part of the design, not an addition after development.

- **Passwords and tokens.** Passwords are hashed with Argon2id, a slow password-hashing function. Dashboard sessions use an HS256 JWT containing the user identifier, role, tenant and expiry. There is one access token and no refresh token.
- **API keys.** A key consists of an 8-character prefix and a secret. Only the SHA-256 hash and the prefix are stored; comparison uses a constant-time function, and the full key is shown once at creation.
- **Secrets at rest.** Channel credentials are encrypted with Fernet and are never returned by the API. All secrets come from environment variables.
- **Personal data minimisation.** Reviewer email addresses and phone numbers are not stored. The author key is an HMAC-SHA256 of the lower-cased identifier with a per-tenant salt. Display names are kept only for the dashboard. Review text is cleared after the retention period.
- **Logging.** Structured JSON logs contain identifiers, counts, timings and status codes only. Review text, display names, email addresses, phone numbers, tokens and secrets are never logged.
- **Abuse limits.** Login attempts are throttled after five failures in 15 minutes for the same address and email, returning 429. Event ingestion is limited per API key to 100 requests per second with a burst of 200, returning 429 with a retry hint. The ingestion limiter is held in memory per API process, which is a known limitation when several API processes run.
- **Outbound requests.** Calls have a fixed 10-second timeout. Webhooks are signed. An optional guard rejects private and loopback addresses so that a tenant cannot make the system call internal services.
- **Dashboard safety.** Review text is rendered as plain text only. Explanations highlight words by slicing character offsets rather than inserting HTML. Cross-origin access is restricted to configured origins.
- **Auditability.** The audit log records administrative changes to policy, rules, channels, API keys, users and tenants. Moderator actions are stored separately as feedback records, with their overrides and confirmed near-duplicate signatures.

These controls reduce the data held and the routes that a mistaken or hostile request can use.

## 3.4. User Interface and User Experience Design

### 3.4.1. Design principles

The dashboard is an English-language React single-page application designed as a moderation console rather than a general administration panel. The design follows five principles.

- One accent colour, dense tables and clear loading, empty and error states, so that an operator can scan many reviews quickly.
- Navigation is filtered by role, and the API enforces the same permissions. Hiding a menu item is therefore a convenience, not the security control.
- The review queue is fully keyboard operable. J and K, or the arrow keys, move between items. H hides the selected item, Enter keeps it, and R restores or C confirms a hidden item. A moderator can handle a large queue without using the mouse.
- Every decision is explainable in the interface. Scores are shown with marks for the review and hide thresholds. Every reason is translated into friendly text, and the words that influenced a score are highlighted and labelled as influential, not as causes.
- The interface states clearly that hiding is reversible, with labels such as "Hidden on the store. Reversible." and "Visible on the store until you decide."

The same principles apply on every screen, so the operator always sees why a decision was made and how to undo it.

### 3.4.2. Screen map

The dashboard has nine screens plus a login page. Table 3.9 lists the implemented screens and the roles that can access them.

*Table 3.9. Dashboard screens and access roles.*

| Screen | Roles | Main content |
|---|---|---|
| Login | All users | Email and password form with an error banner. |
| Overview | Owner, moderator | Cards and charts for the last 7 days, layer shares, top reasons and alerts. |
| Review queue | Owner, moderator | Needs-review and auto-hidden lists, detail drawer and bulk keep or hide. |
| Decisions | Owner, moderator | Filtered decision log with cursor paging and CSV export. |
| Policy & rules | Owner | Mode, thresholds, evidence and guard toggles, impact preview and rule table. |
| Audit | Owner, moderator | CSV upload, progress, summary report and results download. |
| Playground | Owner, moderator | Text and rating form with the dry-run pipeline trace. |
| Integrations | Owner | Channels, connection test, WooCommerce and generic forms, and API keys. |
| Team | Owner, administrator | Users table and add-user form (owner); tenant creation (administrator). |
| System | Owner, administrator | Model status, device, thresholds, queue depth and failed actions. |

Figure 3.9 maps the dashboard screens to the API groups that serve them. Figure 3.10 to Figure 3.12 are reserved for screenshots of three key screens from the running dashboard.

![Figure 3.9. API groups and dashboard screen map](figures/api_screen_map.png)

*Figure 3.9. API groups and the dashboard screens that use them, with access roles.*

**[TO BE ADDED: Figure 3.10. Dashboard overview screen (screenshot to be captured by the author).]**

**[TO BE ADDED: Figure 3.11. Review queue with detail drawer and highlighted explanation words (screenshot to be captured by the author).]**

**[TO BE ADDED: Figure 3.12. Playground pipeline trace (screenshot to be captured by the author).]**

The screens fall into three groups. Overview monitors the system; Review queue and Decisions support daily review work; Policy & rules, Integrations, Team and System hold configuration. On the Team screen, an owner manages users, while an administrator creates a tenant together with its first owner. The Playground and Audit screens let an owner test a text or a file before a policy change. The review queue shows the full text with explanation highlights, score bars with threshold marks, reasons, decision history and optional human labels. A moderator can keep or hide up to 100 items at once.

### 3.4.3. Main user flows

Five user flows describe how the product is used in practice.

1. **A moderator handles borderline reviews.** The moderator opens the review queue, reads the list, opens an item, compares the scores with the threshold marks and reads the reasons. Pressing Enter keeps the item; pressing H hides it. The item leaves the list immediately, and an error rolls the change back. Keeping an item creates an override, so the same normalised text is approved automatically in the future.
2. **An owner tunes the policy.** The owner opens the policy screen, changes a threshold or toggles a guard, and presses the impact preview button to see how many of the last 2,000 decisions would change. After saving, a new policy version is stored, and earlier decisions keep the version they were made with.
3. **An owner connects a store.** The owner opens the integrations screen, adds a WooCommerce channel with the REST keys, and presses Test. The worker then polls the store and executes hide and restore actions. The channel list shows the polling status.
4. **An owner checks old comments.** The owner uploads a CSV file on the audit screen, follows the progress, reads the summary and downloads the results. Audit mode writes no events, no external actions and no memory rows.
5. **An owner or developer tests one text.** In the playground, a text and an optional rating show the full trace from normalisation to the final decision. The worker runs the job; if it does not finish within 8 seconds, the API returns 504 and reports that the worker is busy.

These flows cover the daily work of a moderator and the setup tasks of an owner.

**[TO BE ADDED: UX test results or user comments on the dashboard, if any are collected later. None exist at the time of writing.]**

## 3.5. Technologies Used

The system uses one language for the API, the worker and the pipeline, and one database for both state and the queue. Table 3.10 lists the technologies used in the system, their versions and the reason for each choice.

*Table 3.10. Technologies, versions and roles.*

| Layer | Technology | Version or constraint | Role and reason |
|---|---|---|---|
| Backend language | Python | 3.11 or newer; the Docker image uses 3.11 and the local environment uses 3.12 | Main language for the API, worker, pipeline and model serving. |
| Web framework | FastAPI and uvicorn | FastAPI 0.111 or newer, uvicorn 0.30 or newer | Typed API with automatic documentation; synchronous routes with SQLAlchemy. |
| Data access | SQLAlchemy 2 and psycopg 3, Alembic | SQLAlchemy 2.0 or newer, psycopg 3.1 or newer, Alembic 1.13 or newer | Simple synchronous data access in the API; the worker uses a thread pool. |
| Database | PostgreSQL 16 | Official image | Source of truth and queue with row-level locking; no extra queue system. |
| Validation and settings | Pydantic 2 and pydantic-settings | 2.7 / 2.2 or newer | Request schemas and environment configuration. |
| Authentication and cryptography | PyJWT, argon2-cffi, cryptography | 2.8, 23.1 and 42.0 or newer | JWT signing, Argon2id password hashing and Fernet encryption of channel secrets. |
| HTTP and parsing | httpx, beautifulsoup4, PyYAML | 0.27, 4.12 and 6.0 or newer | Asynchronous calls to WooCommerce and webhooks, HTML stripping and lexicons. |
| Model serving | PyTorch and Transformers | PyTorch 2.2 or newer; Transformers 4.40 or newer | Runs the fine-tuned InfoXLM-base model in the worker only. |
| Numerics | NumPy | 1.26 or newer | Score arrays and evaluation tooling. |
| Frontend | React, Vite and TypeScript | React 18.3, Vite 8, TypeScript 7.0 | Static single-page dashboard built into static files. |
| Frontend data and routing | TanStack Query and React Router | 5.x and 6.x | Server-state caching and role-gated routing; no global state library. |
| Styling and charts | Tailwind CSS and Recharts | Tailwind 3.4, Recharts 2.15 | Utility styling without a component kit; overview charts. |
| Containers | Docker Compose | — | Database, API, worker and optional dashboard service; separate WooCommerce demo stack. |
| Demo store | WordPress, WooCommerce and MariaDB | WordPress with PHP 8.2, MariaDB 11 | Live store for the end-to-end hide and restore demonstration. |
| Testing and linting | pytest, respx, ruff | pytest 8, respx 0.21, ruff 0.5 or newer | Backend tests against a real PostgreSQL database; mocked external HTTP only. |

The choices favour few components and one language for the backend. PostgreSQL also serves as the queue, the dashboard is built into static files, and the container stack includes an optional GPU worker for the model.

## 3.6. Building the Minimum Viable Product

### 3.6.1. Implemented scope

The MVP implements the full set of must-have requirements and the first group of extended requirements. The functionality is organised into nine capability areas, listed in Table 3.11. Each area is complete and covered by automated tests or evaluation evidence.

*Table 3.11. MVP capability areas.*

| Capability area | What was implemented | Result |
|---|---|---|
| Multi-tenant foundation | Tenant, user and role management; login with JWT; ingestion API keys; encrypted channel credentials; audit log. | Every tenant query is scoped to the authenticated principal; three roles are enforced by the API and reflected in the dashboard. |
| Event ingestion | Single and batch ingestion with idempotency and per-key rate limiting; WooCommerce polling; generic API and simulator channels. | Events from a live WooCommerce store and from API clients enter the same queue. |
| Moderation pipeline | Text normalisation shared with training; rule layer with phone, URL, keyword, blacklist and whitelist; duplicate and burst memory; calibrated InfoXLM model as L2. | All four layers run in the worker; each decision records its layer and reason codes. |
| Decision and policy | Pure decision function with 18 golden cases; per-tenant policy, thresholds, modes, low-rating guard and impact preview. | Decisions are auditable and thresholds are configurable without code changes. |
| Reversible external actions | Outbox for hide and restore with exponential backoff; WooCommerce status updates; signed webhooks; override re-check before hiding. | Hiding and restoring work on the demo store; failed actions are visible on the dashboard. |
| Human-in-the-loop queue | Needs-review and auto-hidden tabs; keyboard-driven review; keep, hide, restore and confirm actions; override memory; near-duplicate signatures from confirmed hides. | Moderator corrections change future decisions for the same or similar text. |
| Audit and playground | CSV audit jobs with progress, summary report and downloadable results; synchronous dry-run with full pipeline trace. | Old comments can be assessed before policy changes; single texts can be inspected end to end. |
| Explanations and feedback export | Word-occlusion explanations for review and hide decisions; CSV export of moderator feedback in the training data schema. | Reviewers see which words influenced a score, and future retraining can use human labels. |
| Operations and evaluation | Retention loop; degraded mode; health and model status endpoints; offline evaluation, inference benchmark, load test and error export. | The system runs on one machine, reports its state, and has reproducible evaluation results. |

Taken together, the nine areas cover the path from store ingestion to human review and evaluation.

### 3.6.2. Core features and trial version

The core value of the product is a moderation loop that is automatic but always reversible and accountable. Reviews flow from a store into a layered pipeline. Cheap deterministic checks resolve obvious cases before the model runs. The model scores the remaining texts, and a policy turns the scores into approve, review or hide. Hiding is executed on the store through an outbox and can be undone. Each human decision improves later decisions through overrides and near-duplicate signatures. Owners can inspect every decision and tune thresholds and rules without redeploying the system.

The trial version is the demo tenant created by the seed script, together with the local WooCommerce demo store. The tenant contains an owner, a moderator, a generic API channel, a simulator channel and one API key. A trial run posts reviews from a CSV file, either to a simulator channel with the simulation script or into the WooCommerce store. The reviews are then followed on the dashboard: the queue, the decisions, the detail drawer and the storefront. Model quality and system performance for this version are reported in Chapter 4. The trial version therefore lets a shop see the full loop before it enables active mode.

### 3.6.3. Key value of the MVP

Four properties make the MVP useful for a small shop.

- **Reversible decisions.** Review never hides anything, and the low-rating guard prevents automatic hiding of harsh but legitimate criticism. Nothing is deleted, and every hide can be restored.
- **Cheap checks before the expensive model.** Empty text, overrides, exact-text cache hits and blacklist hide rules are resolved without a model call, which reduces cost and latency.
- **Transparency.** Every decision carries the signals, scores, thresholds and versions that produced it, and the playground shows the full processing trace.
- **Small deployment footprint.** One API process, one worker and one PostgreSQL database cover the whole system, so a small shop can start on a single machine.

Together, these points reduce the risk of a wrong automatic decision and keep the operating cost low for a small shop.

### 3.6.4. Not included in the MVP

The following items are outside the current MVP scope.

- Future extensions: a semantic-similarity layer using vector embeddings, a local language-model resolver for uncertain cases, Prometheus monitoring metrics, an ONNX or CPU-optimised export, a Facebook adapter and a model-versioning interface.
- Non-goals: payments, orders, a custom storefront, a mobile application, single sign-on, email notifications, automatic retraining and deployment, and Shopee or TikTok adapters.
- Synchronisation back from manual status changes made by a moderator in the WooCommerce administration panel is not supported; this is a known limitation.

These items are excluded so that the report focuses on one complete moderation loop instead of broad but shallow coverage.

### 3.6.5. Training data and model selection

The final model is **InfoXLM-base**, a multilingual Transformer pretrained by Microsoft, with a two-label classification head for toxic and spam.

**Dataset.** The unified dataset combines 16 public and generated sources: Jigsaw, ViHSD, VOZ-HSD, ViSpamReviews, ViCTSD, VITHSD, ViSFD, ShopeeReviews, ViSpamLLM, ViHamLLM, AmazonReviews, Deysi, SMSSpam, FakeReviews, vne_dataset and ShopeeReviewsUnaccented. VITHSD contributes one row. Starting from 343,318 raw rows, 3 empty rows were dropped and 15,807 exact duplicate rows were removed, leaving 327,508 distinct normalised texts. Among the duplicates, 1,809 texts had conflicting labels between copies; priority rules kept one label per text, so these 1,809 texts are a subset of the duplicates rather than an extra removal. Balancing and source caps then selected a target of 35,645 base rows for each class (106,935 base rows). A group-disjoint, stratified split by label combination divided these rows so that the final split after augmentation is 80 / 10 / 10; train-only unaccented augmentation added 16,447 rows, giving the 123,382 rows in Table 3.12. Near-duplicate rows, grouped by accent-stripped normalised text (and by reviewer for Amazon reviews), stay in one split, so near-copies of one text do not appear in two splits; the same source can appear in all three splits. The dataset report counts 98,706 training rows; the training notebook removed 6 rows during text validation and the overlap check, leaving 98,700 rows used for training.

*Table 3.12. Splits of the final unified dataset.*

| Split | Rows | Clean | Toxic only | Spam only | Vietnamese | English |
|---|---:|---:|---:|---:|---:|---:|
| Training | 98,706 | 33,308 | 32,776 | 32,622 | 51,623 | 47,083 |
| Validation | 12,337 | 4,164 | 4,095 | 4,078 | 6,451 | 5,886 |
| Test | 12,339 | 4,164 | 4,097 | 4,078 | 6,454 | 5,885 |

*Note.* The dataset build reports 98,706 training rows; the training notebook removed 6 rows during text validation and the overlap check and used 98,700 rows for training.

Figure 3.13 summarises the data preparation steps from the 16 sources to the three final splits.

![Figure 3.13. Training data preparation pipeline](figures/data_pipeline.png)

*Figure 3.13. Training data preparation pipeline, from the 16 sources to the three group-disjoint splits.*

Several properties of the dataset are important for interpreting the results in Chapter 4.

- **Balanced classes.** Clean, toxic-only and spam-only rows each make up about one third of every split. The dataset contains no rows with both labels, because the planned files of generated toxic-and-spam rows were not available.
- **Unaccented augmentation on the training set only.** For training, 50% of the 35,176 Vietnamese base rows (17,588 rows) were sampled and stripped of accents. After skipping 1,059 rows that were already unaccented, removing 2 duplicate copies and dropping 80 copies that collided with existing training, validation or test text, this added 16,447 rows (51,623 Vietnamese rows in training). The validation and test sets contain no augmented rows.
- **Leakage checks.** Exact-text overlap and group overlap between training, validation and test are zero.
- **Source caps and label mapping.** Weak labels from VOZ-HSD are capped at 50% of Vietnamese toxic-only rows, leaving 7,749 of 11,062 rows. When a source labels only one task, the missing other label is stored as 0; for example, ViHSD has no spam label and ViSpamReviews has no toxic label. This convention is a data limitation, described in the data warning below.
- **Label strength.** The dataset marks the origin of each row: human, weak, synthetic, generated by a language model, or unknown. Rows generated by a language model passed a heuristic quality filter; for example, 9,609 of 10,000 ViSpamLLM rows and 9,575 of 10,011 ViHamLLM rows were kept. These labels are weaker than expert labels, which is noted as a limitation.

> **Data warning — missing labels and balanced test set.** When a source labels only one task, the other label is stored as 0 rather than left unknown. The model can therefore learn source-linked shortcuts, such as treating text from a toxic-only source as non-spam. The balanced test set also has about one third clean, one third toxic-only and one third spam-only rows, which does not match the class mix of a real shop; the scores in Chapter 4 are an internal benchmark, not production estimates.

**Training.** All four candidate models use the same training pipeline. Text is cleaned with the shared cleaning function described in the pipeline design, then split into tokens, the subword units that a Transformer reads. Texts are truncated or padded to 256 tokens and trained as multi-label classification with independent toxic and spam outputs. The loss is binary cross-entropy with logits and a positive weight for each label; for InfoXLM the weights are 2.011 for toxic and 2.026 for spam. The InfoXLM configuration uses a learning rate of 2 × 10⁻⁵, per-device training and evaluation batch sizes of 16, and weight decay of 0.01. The run used two Kaggle T4 GPUs, giving an effective training batch of 32 and 3,085 optimizer steps per epoch. The warm-up was 3,701 steps, computed as 6% of the planned 10-epoch schedule at a single-device batch of 16 (about 12% of the planned schedule at an effective batch of 32). Training uses half precision, at most 10 epochs, early stopping with patience 2 and a minimum improvement of 0.001, and selects the saved checkpoint with the lowest validation loss. Early stopping ended the run after 7 epochs, at 21,595 optimizer steps and 362.3 minutes. The best checkpoint was epoch 5, at step 15,425, with a validation loss of 0.1460.

After training, a decision threshold for each label was chosen on the validation set by maximising F1. The values were 0.7199 for toxic and 0.7627 for spam. These thresholds were kept as metadata only. The serving thresholds come from probability calibration on validation logits. The fitted temperatures are 1.7135 for toxic and 1.9733 for spam. Expected calibration error falls from 0.0635 to 0.0271 for toxic and from 0.082 to 0.065 for spam. The calibrated serving thresholds are 0.68 review and 0.91 hide for toxic, and 0.50 review and 0.83 hide for spam. The spam review threshold was raised from 0.30 to the policy minimum of 0.50.

Figure 3.14 shows the training, calibration, selection and export stages described in this section.

![Figure 3.14. Training, calibration and model selection](figures/training_calibration.png)

*Figure 3.14. Training, calibration, model selection and export of the served InfoXLM-base model.*

**Model comparison.** The four candidates are InfoXLM-base, XLM-RoBERTa-base, mBERT (multilingual BERT) and DistilBERT multilingual, all pretrained Transformer encoders. Macro F1 and ROC-AUC are defined in Section 2.4.8. Table 3.13 compares the four candidate models on the same balanced test set, with thresholds selected on the validation set.

*Table 3.13. Comparison of the four models on the balanced test set.*

| Rank | Model | Macro F1 | Toxic F1 | Spam F1 | English Macro F1 | Vietnamese Macro F1 | Training time (minutes) | Best epoch |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | InfoXLM-base | **0.9517** | **0.9384** | **0.9651** | **0.9749** | **0.9279** | 362.3 | 5 |
| 2 | XLM-RoBERTa-base | 0.9421 | 0.9212 | 0.9630 | 0.9668 | 0.9168 | 203.3 | 2 |
| 3 | mBERT | 0.9375 | 0.9193 | 0.9556 | 0.9656 | 0.9085 | 181.4 | 2 |
| 4 | DistilBERT multilingual | 0.9308 | 0.9119 | 0.9497 | 0.9591 | 0.9014 | 98.1 | 2 |

Figure 3.15 shows the same comparison on the balanced test set, which contains 12,339 reviews with about equal clean, toxic-only and spam-only classes. Panel (a) shows macro F1, toxic F1 and spam F1; panel (b) breaks macro F1 down by language.

![Figure 3.15. Comparison of the four models on the balanced test set: (a) macro F1, toxic F1 and spam F1; (b) macro F1 by language](figures/fig3_15_model_comparison.png)

*Figure 3.15. Comparison of the four models on the balanced test set: (a) macro F1, toxic F1 and spam F1; (b) macro F1 by language.*

InfoXLM-base has the highest value on all three metrics in panel (a) and on both languages in panel (b). Vietnamese scores are lower than English scores for all four models. The Vietnamese macro F1 of InfoXLM-base is 0.9279, against 0.9749 for English.

The selection rule compares test macro F1 first, then macro F1 on the weaker language, then toxic F1, then toxic ROC-AUC, and finally training time. InfoXLM-base ranks first on every accuracy metric in the rule, with macro F1 0.0096 above the second model, XLM-RoBERTa-base, so no tie-breaker is needed. The cost is a longer training time: 362.3 minutes compared with 98.1 to 203.3 minutes for the other models. The calibrated InfoXLM-base export is the model used in the system, with version identifier 2026-12-18-infoxlm-base-v2. A numerical parity check between the exported checkpoint and the served model showed a maximum absolute logit difference of 0.0000187.

Figure 3.16 shows the training and validation curves from the four training histories. Panel (a) plots training loss against the training step. Panels (b) and (c) plot validation loss and validation macro F1 against the epoch.

![Figure 3.16. Training and validation curves of the four models: (a) training loss; (b) validation loss; (c) validation macro F1](figures/fig3_16_training_curves.png)

*Figure 3.16. Training and validation curves of the four models: (a) training loss; (b) validation loss; (c) validation macro F1.*

InfoXLM-base trains for seven epochs and reaches its lowest validation loss at epoch 5. The other three models stop after four epochs and select epoch 2 as their best checkpoint. In panel (c), validation macro F1 for InfoXLM-base is 0.9530 at epoch 7, above 0.9504 at epoch 5, while validation loss in panel (b) rises after epoch 5. The best-checkpoint rule therefore selects epoch 5. InfoXLM-base also has the longest training time of the four models, as Table 3.13 shows.
