"""Generate the architecture, sequence, flow and state diagrams for Chapter 3.

Every diagram uses only facts from the ShopShield AI code, database schema and
configuration. Labels are in English.

Files written to this folder (SVG + PNG):
  deployment_diagram      Docker Compose services and ports
  backend_components      API process, worker loops and shared modules
  pipeline_flow           moderation layers and the decision flow
  moderation_sequence     one moderation cycle across components
  lifecycle_states        event, review, visibility and action states
  queue_failure_flow      queue claiming, retries, degraded mode and outbox
  data_pipeline           training data construction steps
  training_calibration    training, calibration and model selection
  api_screen_map          API groups and dashboard screens

Run: python3 final_reports/draft/figures/make_ch3_diagrams.py
Requires: PyMuPDF (fitz).
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_diagrams import LINE, SVG, save  # noqa: E402

OUT = Path(__file__).resolve().parent

BLUE = ("#E8F1FB", "#4A7DBD")
GREEN = ("#EAF4EA", "#4C9A5B")
ORANGE = ("#FFF3E0", "#D98E2B")
PURPLE = ("#EEF0FB", "#5B6BB5")
PINK = ("#FDF0F5", "#B5568B")
YELLOW = ("#FFF7E6", "#C98A1B")
GREY = ("#F5F7FA", "#8C96A5")
WHITE = ("#FFFFFF", "#7A8797")


def defs() -> str:
    return (
        '<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" '
        'markerHeight="10" markerUnits="userSpaceOnUse" orient="auto-start-reverse">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker>'
    )


def box(s, x, y, w, h, title, lines=(), fill=WHITE, stroke=None, ts=13, ls=11.5,
        title_color="#1f2937"):
    fill_c, stroke_c = fill
    s.rect(x, y, w, h, fill=fill_c, stroke=stroke or stroke_c, rx=8, sw=1.4)
    s.text(x + 12, y + 23, title, size=ts, weight="bold", fill=title_color)
    for i, line in enumerate(lines):
        s.text(x + 12, y + 45 + i * 17, line, size=ls)


def arrow(s, pts, label=None, lx=None, ly=None, dashed=False, color=LINE, size=10.5,
          anchor="middle"):
    d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    dash = ' stroke-dasharray="6 4"' if dashed else ""
    s.add(
        f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.5" '
        f'stroke-linejoin="round" stroke-linecap="round" marker-end="url(#arrow)"{dash}/>'
    )
    if label:
        if lx is None:
            lx = (pts[0][0] + pts[-1][0]) / 2
        if ly is None:
            ly = (pts[0][1] + pts[-1][1]) / 2 - 4
        w = max(30, len(label) * size * 0.52 + 10)
        bx = lx - w / 2 if anchor == "middle" else (lx - w if anchor == "end" else lx)
        s.add(
            f'<rect x="{bx:.1f}" y="{ly - size:.1f}" width="{w:.1f}" '
            f'height="{size + 5:.1f}" fill="#FFFFFF"/>'
        )
        s.text(lx, ly, label, size=size, fill="#374151", anchor=anchor)


def line(s, pts, color=LINE, dashed=False):
    d = "M " + " L ".join(f"{x},{y}" for x, y in pts)
    dash = ' stroke-dasharray="5 5"' if dashed else ""
    s.add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="1.2"{dash}/>')


# ---------------------------------------------------------------------------
# Figure 3.5 in the chapter: deployment
# ---------------------------------------------------------------------------

def deployment() -> None:
    W, H = 1200, 880
    s = SVG(W, H)

    s.rect(20, 20, 1160, 820, fill="#FAFBFC", stroke="#C9D1DB", sw=1.2)
    s.text(36, 44, "HOST MACHINE — Linux x86-64 · Docker Engine · NVIDIA Container Toolkit",
           size=11, weight="bold", fill="#6B7280")

    # ShopShield stack
    s.rect(40, 68, 700, 740, fill="#F5F8FD", stroke="#4A7DBD", sw=1.3)
    s.text(56, 90, "Compose stack — ShopShield service",
           size=14, weight="bold", fill="#1f2937")

    box(s, 70, 112, 270, 96, "web  (production profile)",
        ["Nginx 1.27 serves the built dashboard", "host port 5173 → container port 80",
         "browser calls the API on port 8000", "login uses a signed token (JWT)"], fill=ORANGE)
    box(s, 70, 258, 280, 138, "api — FastAPI (uvicorn)",
        ["port 8000 · built from the backend image", "settings and secrets from the environment",
         "mounts the model directory read-only", "never loads the ML model",
         "waits until the database is healthy"], fill=GREEN)
    box(s, 400, 258, 310, 138, "worker  (CPU, default)",
        ["same image as the API · five asyncio loops", "loads the model once",
         "mounts the model directory read-only", "default when no GPU is requested",
         "waits until the database is healthy"], fill=PINK)
    box(s, 400, 432, 310, 116, "worker-gpu  (GPU profile)",
        ["same image and command", "one NVIDIA device · automatic device selection",
         "used instead of the default worker", "only one worker runs at a time"],
        fill=PINK)
    box(s, 70, 450, 280, 142, "db — PostgreSQL 16",
        ["port 5432 · persistent data volume", "health check: pg_isready",
         "events (queue) · decisions · actions · config", "shared by the API and the worker",
         "port 5432 published on the host"], fill=PURPLE)
    box(s, 400, 600, 310, 106, "models volume (read-only)",
        ["mounted read-only at /models", "model weights + tokenizer + metadata",
         "mounted by the API, worker and GPU worker"], fill=YELLOW)
    box(s, 70, 630, 280, 96, "environment file (optional)",
        ["supplies settings not stored in the image", "secrets come from the environment",
         "database URL and model directory set by Compose"], fill=GREY)

    arrow(s, [(210, 396), (210, 450)], "SQL :5432", lx=216, ly=428, anchor="start")
    arrow(s, [(490, 396), (490, 414), (335, 414), (335, 450)],
          "SQL :5432 (thread pool)", lx=414, ly=408)
    arrow(s, [(555, 548), (555, 600)], "read-only mount", lx=560, ly=578, anchor="start",
          dashed=True)

    # WooCommerce demo stack
    s.rect(850, 68, 310, 508, fill="#FFF9F5", stroke="#D98E2B", sw=1.3)
    s.text(866, 90, "Compose stack — WooCommerce demo store",
           size=13, weight="bold", fill="#1f2937")
    box(s, 870, 112, 270, 116, "wordpress",
        ["WordPress with PHP 8.2", "port 8080 · WooCommerce reviews API",
         "persistent volume for WordPress files"], fill=ORANGE)
    box(s, 870, 262, 270, 96, "db",
        ["MariaDB 11", "persistent database volume", "health check ready"], fill=BLUE)
    box(s, 870, 392, 270, 96, "wpcli",
        ["WordPress CLI", "setup and seed helper", "shares the WordPress volume"], fill=GREY)
    arrow(s, [(1005, 228), (1005, 262)], "database :3306", lx=1011, ly=249, anchor="start")

    # worker <-> store arrows routed through the gap between the two stacks
    arrow(s, [(870, 160), (790, 160), (790, 285), (710, 285)],
          "poll reviews", lx=830, ly=152, dashed=True, size=9.6)
    arrow(s, [(710, 330), (810, 330), (810, 200), (870, 200)],
          "hide / restore", lx=760, ly=322, size=9.6)

    s.text(866, 506, "The worker polls reviews and sends hide / restore", size=10.0,
           fill="#6B7280")
    s.text(866, 522, "through the store REST API on host port 8080.", size=10.0,
           fill="#6B7280")
    s.text(866, 538, "The browser opens the dashboard on :5173", size=10.0,
           fill="#6B7280")
    s.text(866, 554, "and the API on :8000.", size=10.0,
           fill="#6B7280")

    # external client / store
    s.rect(850, 596, 310, 204, fill="#F8FAFC", stroke="#8C96A5", sw=1.2)
    s.text(866, 620, "External client or platform", size=13, weight="bold")
    s.text(866, 643, "POST /v1/events or /batch (API key)", size=10.6)
    s.text(866, 661, "Generic API channel: ShopShield calls", size=10.6)
    s.text(866, 678, "the tenant webhook for hide / restore,", size=10.6)
    s.text(866, 695, "signed with HMAC-SHA256.", size=10.6)
    s.text(866, 720, "Simulator channel: no external actions.", size=10.0, fill="#6B7280")
    s.text(866, 737, "WooCommerce channel: polled every 15 s", size=10.0, fill="#6B7280")
    s.text(866, 754, "by default; hide sets status hold and", size=10.0, fill="#6B7280")
    s.text(866, 771, "restore sets status approved.", size=10.0, fill="#6B7280")

    s.text(40, 862,
           "Only the db volume and the read-only models directory are shared with the host. The API never imports PyTorch; the worker loads the model once.",
           size=11, fill="#6B7280")
    save("deployment_diagram", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.2 in the chapter: backend and worker components
# ---------------------------------------------------------------------------

def backend_components() -> None:
    W, H = 1080, 760
    s = SVG(W, H)

    # API process frame
    s.rect(30, 30, 490, 300, fill="#F2F9F2", stroke="#4C9A5B", sw=1.4)
    s.text(46, 53, "API process — FastAPI (uvicorn)", size=15, weight="bold")
    s.text(46, 70, "Handles HTTP requests and configuration. Does not load the model.",
           size=11.2, fill="#4B5563")
    routers = [
        "Auth", "Events & batch", "Queue & feedback", "Stats",
        "Policy", "Rules", "Channels", "API keys",
        "Users", "Tenants", "Audit & dry-run", "System",
    ]
    for i, name in enumerate(routers):
        cx = 46 + (i % 3) * 152
        cy = 88 + (i // 3) * 52
        s.rect(cx, cy, 142, 40, fill="#FFFFFF", stroke="#7FB58B", rx=6, sw=1.1)
        s.text(cx + 71, cy + 25, name, size=11.5, anchor="middle", weight="bold")

    box(s, 30, 350, 490, 62, "Core modules",
        ["config · security (JWT, Argon2id, API keys) · logging · rate limit · errors"],
        fill=GREY, ts=12.5)
    box(s, 30, 445, 490, 160, "Database layer — PostgreSQL 16 (SQLAlchemy models)",
        ["events (queue) · decisions · actions (outbox) · feedback",
         "overrides · spam_signatures · audit_jobs · audit_items · audit_log",
         "tenants · users · api_keys · channels · rules",
         "tenant-scoped queries; row-level locks for the queue"],
        fill=PURPLE, ts=12.5)

    # Worker frame
    s.rect(560, 30, 490, 300, fill="#FDF3F8", stroke="#B5568B", sw=1.4)
    s.text(576, 53, "Worker process — five asyncio loops", size=15, weight="bold")
    s.text(576, 70, "One process runs five asyncio loops; the model is loaded once.",
           size=11.2, fill="#4B5563")
    loops = [
        ("Pipeline loop", "claims events, runs the pipeline, persists decisions"),
        ("Jobs loop", "dry-run traces and CSV audit jobs through the shared preview"),
        ("Poller loop", "polls active store channels every 15 s by default"),
        ("Actions loop", "executes the outbox: hide / restore with backoff"),
        ("Retention loop", "daily: clears old review text and old audit items"),
    ]
    for i, (name, desc) in enumerate(loops):
        y = 86 + i * 46
        s.rect(576, y, 458, 38, fill="#FFFFFF", stroke="#D391B3", rx=6, sw=1.1)
        s.text(588, y + 16, name, size=11.8, weight="bold")
        s.text(588, y + 31, desc, size=10.5, fill="#4B5563")

    # Shared worker modules
    box(s, 560, 360, 240, 150, "Moderation core",
        ["normalise (model + rule views)", "rules and evidence",
         "overrides, exact cache, SimHash", "burst count",
         "decision function — pure", "pipeline: plan, batch, persist"],
        fill=ORANGE, ts=12.5, ls=11)
    box(s, 820, 360, 230, 150, "ML layer",
        ["model backend interface", "PyTorch backend (InfoXLM)", "dummy backend (dev / tests)",
         "model metadata / versions", "temperature calibration",
         "word-occlusion explanation"],
        fill=YELLOW, ts=12.5, ls=11)
    box(s, 560, 535, 490, 120, "Integration layer — used by poller and actions loops",
        ["WooCommerce adapter: poll reviews, hide = status hold, restore = approved",
         "Generic API adapter: signed webhook for hide / restore",
         "Simulator channel: decisions only, no external actions",
         "Poller helpers · actions outbox execution"],
        fill=BLUE, ts=12.5, ls=11)

    arrow(s, [(275, 330), (275, 350)], "calls", lx=280, ly=344, anchor="start")
    arrow(s, [(275, 412), (275, 445)], "SQL", lx=280, ly=432, anchor="start")
    arrow(s, [(680, 330), (680, 360)], "pipeline and jobs loops", lx=680, ly=348)
    arrow(s, [(800, 470), (820, 470)])
    arrow(s, [(560, 600), (540, 600), (540, 570), (520, 570)])

    s.text(30, 650, "Shared modules: config, security, logging, errors and database models.",
           size=11.5, fill="#4B5563")
    s.text(30, 672, "The API never loads the model. Only the worker runs moderation, polling, external actions and retention.",
           size=11.5, fill="#4B5563")
    s.text(30, 694, "A slow model therefore cannot block API responses; the worker and API communicate only through PostgreSQL.",
           size=11.5, fill="#4B5563")
    save("backend_components", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.4 in the chapter: moderation sequence
# ---------------------------------------------------------------------------

def moderation_sequence() -> None:
    W, H = 1320, 840
    s = SVG(W, H)

    lanes = [
        (95, "Store / channel", ORANGE),
        (300, "API process", GREEN),
        (515, "PostgreSQL", PURPLE),
        (760, "Worker: poller + pipeline", PINK),
        (1000, "Worker: actions", PINK),
        (1225, "Dashboard / moderator", BLUE),
    ]
    for x, name, (fill_c, stroke_c) in lanes:
        s.rect(x - 82, 20, 164, 44, fill=fill_c, stroke=stroke_c, rx=7, sw=1.3)
        s.text(x, 45, name, size=11.2, weight="bold", anchor="middle")
        line(s, [(x, 64), (x, 754)], color="#9CA3AF", dashed=True)

    def msg(y, x1, x2, text, dashed=False, size=9.5, tx=None):
        arrow(s, [(x1, y), (x2, y)], dashed=dashed)
        center = (x1 + x2) / 2 if tx is None else tx
        w = len(text) * size * 0.53 + 8
        # Keep the arrow line continuous; mask only the lifeline behind the
        # caption, which sits just above the line.
        s.add(
            f'<rect x="{center - w / 2:.1f}" y="{y - size - 5:.1f}" width="{w:.1f}" '
            f'height="{size + 4:.1f}" fill="#FFFFFF"/>'
        )
        s.text(center, y - 5, text, size=size, fill="#374151", anchor="middle")

    msg(98, 95, 300, "1a. POST /v1/events or /batch with an API key")
    msg(128, 760, 95, "1b. poller fetches new reviews", dashed=True)
    msg(160, 300, 515, "store event, status queued; return 202")
    msg(190, 760, 515, "store polled events (duplicates ignored)")
    msg(220, 760, 515, "claim batch; skip rows locked by another worker")

    # self-processing note beside the worker: pipeline lifeline only
    s.rect(776, 238, 214, 108, fill="#FFFFFF", stroke="#D391B3", rx=7, sw=1.2)
    s.text(788, 256, "Worker pipeline (per event)", size=10.4, weight="bold")
    for i, step in enumerate([
        "L0 normalise → memory / cache",
        "rules → near-duplicate → burst",
        "InfoXLM batch → decision",
        "explain only REVIEW / HIDE",
    ]):
        s.text(788, 275 + i * 16, step, size=9.7)
    arrow(s, [(760, 292), (776, 292)], color="#D391B3")

    msg(376, 760, 515, "one transaction: decision, state, action if HIDE")
    msg(412, 1225, 300, "2a. GET /v1/queue or /v1/events/{id} (JWT)")
    msg(442, 300, 515, "read tenant-scoped rows (queue, decisions, feedback)")
    msg(466, 515, 300, "rows", dashed=True)
    msg(494, 300, 1225, "2b. items with scores, reasons, thresholds and explanations", dashed=True)
    msg(530, 1000, 515, "3a. claim due action (pending, due now)")
    msg(560, 1000, 95, "3b. hide (status hold) or restore (status approved) over REST")
    msg(588, 95, 1000, "3c. adapter response: success / retryable / permanent error", dashed=True)
    msg(618, 1000, 515, "3d. action done; visibility hidden / visible on success")
    msg(652, 1225, 300, "4a. POST /v1/events/{id}/feedback (keep, hide, restore, confirm)")
    msg(680, 300, 515, "4b. feedback row, override, review resolved; queue action if needed")
    msg(704, 515, 300, "committed", dashed=True)
    msg(730, 300, 1225, "4c. updated review state and visibility", dashed=True)

    s.text(40, 790,
           "Only hide and restore change the store; nothing is deleted or edited. A moderator keep cancels a pending hide before it reaches the store.",
           size=10.8, fill="#6B7280")
    s.text(40, 810,
           "Poller, pipeline and actions run in the same worker process as five asynchronous loops; only the database is shared with the API.",
           size=10.8, fill="#6B7280")
    save("moderation_sequence", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.8 in the chapter: moderation pipeline and decision flow
# ---------------------------------------------------------------------------

def pipeline_flow() -> None:
    W, H = 1120, 1030
    s = SVG(W, H)

    # main column
    box(s, 70, 36, 330, 54, "Event claimed by the pipeline loop",
        ["queued, or processing for more than 2 minutes"], fill=GREY, ts=12.5)

    box(s, 70, 126, 330, 86, "L0 — Normalise",
        ["model text: HTML strip · NFKC · whitespace · cap 3,000",
         "rule text: folds diacritics, de-obfuscates, leet/teen-code",
         "outputs: hashes, empty-text flag, two text views"],
        fill=BLUE, ts=13)
    box(s, 70, 252, 330, 58, "Moderator override for the normalised text?",
        ["keep or hide verdict saved by a moderator"], fill=ORANGE, ts=12.5)
    box(s, 70, 348, 330, 60, "Exact-text cache hit?",
        ["same text, policy and model version · 7 days · non-shadow"], fill=ORANGE, ts=12.5)
    box(s, 70, 448, 330, 92, "L1 — Rules and evidence",
        ["contact evidence: phone · URL · keyword",
         "tenant whitelist removes contact evidence",
         "blacklist HIDE short-circuits the pipeline"],
        fill=GREEN, ts=13)
    box(s, 70, 580, 330, 76, "L1.5 — Duplicate and burst",
        ["SimHash near-duplicate (bands, Hamming ≤ 3, 30 days)",
         "burst: author has 3+ events in 10 min (including this)"],
        fill=YELLOW, ts=13)
    box(s, 70, 696, 330, 76, "L2 — Model batch",
        ["InfoXLM-base on survivors · sub-batch 16 · fp16 on CUDA",
         "calibrated toxic and spam scores; model error → none"],
        fill=PINK, ts=13)
    box(s, 70, 812, 330, 104, "Decision function — pure",
        ["policy thresholds adjusted by evidence, then floors",
         "probability ≥ hide → HIDE signal · ≥ review → REVIEW signal",
         "burst / near-dup upgrade · low-rating and review-only guards",
         "result: decision, labels, reasons, thresholds, layer"],
        fill=PURPLE, ts=13, ls=11)

    # callouts on the right
    callouts = [
        (116, "Text is empty → APPROVE (L0)", "the model is never called"),
        (242, "Override → APPROVE or HIDE (L1 memory)", "keep / hide result reused"),
        (336, "Cache hit → reuse stored decision (L1 memory)", "no rules and no model call"),
        (436, "Blacklist HIDE → HIDE (L1 rules)", "skips near-dup and model"),
        (566, "Model unavailable → no scores", "phone/URL (if enabled) → REVIEW in degraded mode"),
    ]
    for y, t1, t2 in callouts:
        s.rect(470, y, 330, 55, fill="#FFFFFF", stroke="#9CA3AF", rx=7, sw=1.1)
        s.text(482, y + 21, t1, size=11.2, weight="bold")
        s.text(482, y + 39, t2, size=10.4, fill="#4B5563")
    for y_src, y_dst in [(163, 143), (281, 269), (378, 363), (494, 463), (734, 593)]:
        arrow(s, [(400, y_src), (470, y_dst)], color="#6B7280")

    # algorithm details panel
    s.rect(830, 126, 272, 330, fill="#F8F9FC", stroke="#8C96A5", rx=7, sw=1.1)
    s.text(842, 149, "Evidence adjustments", size=12, weight="bold")
    for i, t in enumerate([
        "phone/URL (not whitelisted):",
        "  spam review −0.30 · hide −0.10",
        "soft toxic lexicon hit:",
        "  toxic review −0.30",
        "floors: review ≥ 0.20 · hide ≥ 0.80",
        "if hide ≤ review: hide = min(0.999, review+0.05)",
        "",
        "Combination rules:",
        "burst upgrades to HIDE when spam",
        "severity ≥ REVIEW; near-dup upgrades",
        "to HIDE if the neighbour was confirmed",
        "or spam severity ≥ REVIEW",
        "",
        "Guards:",
        "low rating ≤ 2 with only the toxic model signal",
        "and toxic probability < 0.99 → REVIEW",
        "review-only mode: HIDE → REVIEW",
        "shadow mode: stored only, no action",
    ]):
        s.text(842, 170 + i * 15.5, t, size=10.2)
    box(s, 830, 478, 272, 132, "Outputs",
        ["APPROVE: visible, no queue", "REVIEW: visible, in moderator queue",
         "HIDE: stored; active store channel queues", "a reversible outbox hide action",
         "Labels: toxic, spam, both or none"],
        fill=GREEN, ts=12.5, ls=10.8)

    # outputs at bottom
    outs = [
        (70, "APPROVE", "clean · visible", GREEN),
        (325, "REVIEW", "in moderator queue · visible", ORANGE),
        (580, "HIDE", "reversible store hide (active mode)", PINK),
    ]
    for x, name, desc, fillc in outs:
        s.rect(x, 928, 220, 54, fill=fillc[0], stroke=fillc[1], rx=7, sw=1.3)
        s.text(x + 110, 951, name, size=13, weight="bold", anchor="middle")
        s.text(x + 110, 969, desc, size=10.2, anchor="middle", fill="#4B5563")
    arrow(s, [(150, 916), (170, 928)])
    arrow(s, [(235, 916), (420, 928)])
    arrow(s, [(300, 916), (650, 928)])
    s.text(840, 958, "Persist one transaction per event:", size=11, weight="bold")
    s.text(840, 975, "decision · event state · action/signature (HIDE)", size=10.5)
    s.text(840, 991, "explanations only for REVIEW / HIDE", size=10.5)
    arrow(s, [(805, 955), (830, 955)], dashed=True)

    # main flow arrows
    for y1, y2 in [(90, 126), (212, 252), (310, 348), (408, 448), (540, 580),
                   (656, 696), (772, 812)]:
        arrow(s, [(235, y1), (235, y2)])
    s.text(40, 1005,
           "Shadow mode stores the decision and creates no external action. Review-only mode downgrades every HIDE to REVIEW.",
           size=10.5, fill="#6B7280")
    save("pipeline_flow", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.7 in the chapter: lifecycle states
# ---------------------------------------------------------------------------

def lifecycle_states() -> None:
    W, H = 1080, 956
    s = SVG(W, H)

    # A. event status
    s.rect(30, 24, 1020, 200, fill="#F7FAF7", stroke="#7FB58B", sw=1.2)
    s.text(44, 48, "A. Event processing states", size=13.5, weight="bold")
    box(s, 70, 66, 170, 62, "queued", ["waiting in the queue"], fill=BLUE, ts=13)
    box(s, 360, 66, 190, 62, "processing", ["locked by one worker"], fill=YELLOW, ts=13)
    box(s, 690, 66, 170, 62, "done", ["decision persisted"], fill=GREEN, ts=13)
    box(s, 420, 148, 170, 50, "failed", ["attempts ≥ 3"], fill=ORANGE, ts=12.5)
    arrow(s, [(240, 97), (360, 97)], "claim: attempts + 1", lx=300, ly=88)
    arrow(s, [(550, 97), (690, 97)], "persist succeeds", lx=620, ly=88)
    arrow(s, [(400, 128), (400, 166), (240, 166), (240, 130)],
          "failure and attempts < 3", lx=320, ly=182, size=9.6)
    arrow(s, [(455, 128), (455, 148)], "attempts ≥ 3", lx=462, ly=142, anchor="start")
    s.text(70, 210,
           "An event left in processing for more than 2 minutes can be claimed again by any worker; rows locked by another worker are skipped.",
           size=10.4, fill="#4B5563")

    # B. review / visibility
    s.rect(30, 238, 1020, 438, fill="#FDF8F2", stroke="#D98E2B", sw=1.2)
    s.text(44, 262, "B. Review state, visibility and moderator actions",
           size=13.5, weight="bold")
    box(s, 50, 290, 280, 92, "visible · review pending",
        ["REVIEW decision, or a HIDE", "whose store action has not succeeded"],
        fill=ORANGE, ts=11.8, ls=10.5)
    box(s, 430, 290, 280, 92, "hidden · review pending",
        ["auto-hidden on the store", "waiting for confirm or restore"],
        fill=PURPLE, ts=11.8, ls=10.5)
    box(s, 760, 290, 280, 92, "visible · no queue item",
        ["APPROVE decision; no queue item", "no external action"],
        fill=GREY, ts=11.8, ls=10.5)
    box(s, 50, 520, 280, 90, "visible · review resolved",
        ["after keep, after restore succeeds,", "or while a hide action is queued"],
        fill=GREEN, ts=12, ls=10.5)
    box(s, 430, 520, 280, 90, "hidden · review resolved",
        ["after hide succeeds, or after confirm", "restore or confirm still accepted"],
        fill=GREEN, ts=12, ls=10.5)

    # top transitions: auto-hide and review resolution
    arrow(s, [(330, 336), (430, 336)], "auto-hide succeeds", lx=380, ly=327, size=9.5)
    arrow(s, [(130, 382), (130, 520)], "keep, or hide queued", lx=138, ly=454, anchor="start",
          size=10.2)
    arrow(s, [(570, 382), (570, 520)], "confirm, or restore queued", lx=578, ly=454,
          anchor="start", size=10.2)

    # visibility transitions happen only after the store action succeeds
    arrow(s, [(330, 548), (430, 548)], "hide succeeds", lx=380, ly=540, size=9.4)
    arrow(s, [(430, 580), (330, 580)], "restore succeeds", lx=380, ly=598, size=9.4)

    s.rect(760, 418, 280, 192, fill="#FFFFFF", stroke="#C9D1DB", rx=7, sw=1.1)
    s.text(774, 440, "What a moderator action stores", size=12, weight="bold")
    for i, line in enumerate([
        "keep / restore → keep override;",
        "  related signatures are revoked",
        "hide / confirm → hide override;",
        "  signature added or promoted",
        "every action writes a feedback row",
        "the review state is set immediately",
        "visibility changes only after the",
        "store confirms the action",
    ]):
        s.text(774, 462 + i * 16, line, size=10.2)

    s.text(50, 640,
           "A pending hide is cancelled before it reaches the store when a keep override exists. A moderator keep never hides anything.",
           size=10.6, fill="#4B5563")
    s.text(50, 658,
           "A queued restore or hide leaves visibility unchanged until the store confirms the action.",
           size=10.6, fill="#4B5563")

    # C. action status
    s.rect(30, 692, 1020, 236, fill="#F7F8FC", stroke="#8C96A5", sw=1.2)
    s.text(44, 716, "C. External action states", size=13.5, weight="bold")
    box(s, 70, 762, 210, 62, "pending", ["queued in the outbox"], fill=BLUE, ts=12.5)
    box(s, 430, 762, 260, 62, "done", ["store accepted; visibility updated"], fill=GREEN, ts=12.5)
    box(s, 790, 762, 210, 62, "failed", ["final error stored"], fill=ORANGE, ts=12.5)
    arrow(s, [(280, 793), (430, 793)], "adapter succeeds", lx=355, ly=785)
    arrow(s, [(110, 762), (110, 734), (200, 734), (200, 762)])
    s.text(212, 739,
           "retryable failure and attempts < 5: backoff 30 s, 2 min, 10 min, 1 h",
           size=10.0, fill="#374151")
    arrow(s, [(175, 824), (175, 848), (895, 848), (895, 824)])
    s.text(535, 841, "permanent failure or fifth failed attempt", size=10.0,
           fill="#374151", anchor="middle")
    s.text(70, 890,
           "A pending hide is marked done with the error note 'cancelled by moderator keep' when a keep override exists.",
           size=10.4, fill="#4B5563")
    s.text(70, 908,
           "Shadow-mode decisions create no actions. Simulator channels never create external actions.",
           size=10.4, fill="#4B5563")
    save("lifecycle_states", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.9 in the chapter: training data pipeline
# ---------------------------------------------------------------------------

def data_pipeline() -> None:
    W, H = 1120, 800
    s = SVG(W, H)

    box(s, 30, 36, 330, 112, "1. Sources (16)",
        ["Jigsaw · ViHSD · VOZ-HSD · ViSpamReviews",
         "ViCTSD · VITHSD (1 row) · ViSFD · ShopeeReviews",
         "LLM / synthetic / foreign sources",
         "raw rows: 343,318"],
        fill=ORANGE, ts=13, ls=10.6)
    box(s, 395, 36, 330, 112, "2. Validate and clean",
        ["empty rows dropped: 3",
         "exact duplicate rows removed: 15,807",
         "1,809 duplicate texts had conflicting labels",
         "(a subset of duplicates); 327,508 texts remain"],
        fill=BLUE, ts=13, ls=10.4)
    box(s, 760, 36, 330, 112, "3. Normalise labels",
        ["toxic = 1 / spam = 1 per source mapping",
         "single-task sources: other label = 0",
         "origin: human · weak · synthetic · llm",
         "no both-label rows are available"],
        fill=PURPLE, ts=13, ls=10.6)

    box(s, 30, 204, 330, 112, "4. Balance and cap classes",
        ["target 35,645 base rows per class",
         "VOZ-HSD capped at 50% of vi toxic-only",
         "limited by toxic-only → 106,935 base rows",
         "selected before split and augmentation"],
        fill=GREEN, ts=13, ls=10.6)
    box(s, 395, 204, 330, 112, "5. Group-disjoint split",
        ["near-duplicate groups stay in one split",
         "Amazon grouped by reviewer; others by text",
         "split fractions solve for final 80 / 10 / 10",
         "overlap checks: exact text = 0 · groups = 0"],
        fill=YELLOW, ts=13, ls=10.3)
    box(s, 760, 204, 330, 112, "6. Train-only augmentation",
        ["50% of 35,176 vi training rows sampled",
         "2 duplicate and 80 colliding copies dropped",
         "+16,447 unaccented rows; final total 123,382"],
        fill=PINK, ts=13, ls=10.5)

    box(s, 30, 396, 330, 112, "Test split — 12,339 rows",
        ["clean 4,164 · toxic 4,097 · spam 4,078",
         "Vietnamese 6,454 · English 5,885",
         "held out from training and threshold choice",
         "no augmented rows"],
        fill=BLUE, ts=13, ls=10.5)
    box(s, 395, 396, 330, 112, "Validation split — 12,337 rows",
        ["clean 4,164 · toxic 4,095 · spam 4,078",
         "Vietnamese 6,451 · English 5,886",
         "used for thresholds and calibration",
         "no augmented rows"],
        fill=BLUE, ts=13, ls=10.5)
    box(s, 760, 396, 330, 112, "Training split — 98,706 rows",
        ["clean 33,308 · toxic 32,776 · spam 32,622",
         "Vietnamese 51,623 · English 47,083",
         "82,259 base + 16,447 unaccented copies",
         "training notebook uses 98,700 rows (6 dropped)"],
        fill=BLUE, ts=13, ls=10.3)

    arrow(s, [(360, 92), (395, 92)])
    arrow(s, [(725, 92), (760, 92)])
    arrow(s, [(925, 148), (925, 174), (195, 174), (195, 204)],
          "after de-duplication", lx=555, ly=167)
    arrow(s, [(360, 260), (395, 260)])
    arrow(s, [(725, 260), (760, 260)])
    arrow(s, [(430, 316), (430, 354), (195, 354), (195, 396)],
          "test", lx=310, ly=348)
    arrow(s, [(560, 316), (560, 396)], "validation", lx=566, ly=360, anchor="start")
    arrow(s, [(925, 316), (925, 396)], "train, then augment", lx=931, ly=360, anchor="start")

    s.rect(30, 534, 1060, 236, fill="#FAFAFB", stroke="#C9D1DB", rx=8, sw=1.1)
    s.text(46, 558, "Shares and rules after the split", size=13, weight="bold")
    notes = [
        "• Each split is close to one third clean, one third toxic-only and one third spam-only; no row carries both labels.",
        "• Clean and spam are split about 50/50 between Vietnamese and English; Vietnamese toxic-only is slightly prioritised (50.8% of toxic-only).",
        "• VOZ-HSD weak labels are capped at 50% of Vietnamese toxic-only rows: 7,749 of 11,062 rows kept.",
        "• VITHSD overlaps ViHSD heavily (10,000 of 10,001 rows); priority de-duplication keeps ViHSD labels and 1 VITHSD row.",
        "• Language-model rows pass a heuristic quality filter: ViSpamLLM 9,609 / 10,000 and ViHamLLM 9,575 / 10,011 rows kept.",
        "• Source label conventions: ViHSD toxic only; ViSpamReviews spam only; ViSFD, ShopeeReviews and AmazonReviews clean.",
        "• Single-task sources receive 0 for the missing task; this can teach source shortcuts (see the data warning in the text).",
        "• The test set is balanced and not augmented; its scores are an internal benchmark, not production rates.",
    ]
    for i, line in enumerate(notes):
        s.text(46, 586 + i * 22, line, size=10.7)
    save("data_pipeline", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.10 in the chapter: training, calibration and selection
# ---------------------------------------------------------------------------

def training_calibration() -> None:
    W, H = 1120, 700
    s = SVG(W, H)

    box(s, 40, 50, 250, 100, "Unified data split",
        ["training 98,700 rows", "validation 12,337 rows", "test 12,339 rows"],
        fill=BLUE, ts=13, ls=11)
    box(s, 360, 36, 430, 132, "Shared training setup — 4 candidate models",
        ["InfoXLM-base · XLM-RoBERTa-base · mBERT · DistilBERT",
         "multilabel head (toxic, spam) · weighted binary cross-entropy",
         "per-device batch 16 (effective 32 on 2×T4) · max 256 tokens",
         "LR 2 × 10⁻⁵ (Distil 3 × 10⁻⁵) · max 10 epochs",
         "early stopping patience 2 · weight decay 0.01"],
        fill=GREEN, ts=12.5, ls=10.8)
    box(s, 850, 50, 230, 100, "Validation thresholds",
        ["per label, chosen by maximum F1",
         "InfoXLM: toxic 0.7199 · spam 0.7627",
         "stored as metadata only"],
        fill=ORANGE, ts=12.5, ls=10.8)

    box(s, 40, 216, 250, 116, "Serving thresholds",
        ["toxic review 0.68 · hide 0.91",
         "spam review 0.50 · hide 0.83",
         "spam review clamped from 0.30 to 0.50",
         "base default policy: 0.60 / 0.95"],
        fill=ORANGE, ts=12.5, ls=10.5)
    box(s, 360, 216, 430, 116, "Test comparison and selection rule",
        ["test macro F1 → weaker-language macro F1 → toxic F1",
         "→ toxic ROC-AUC → training time",
         "InfoXLM-base: macro F1 0.9517 · toxic 0.9384 · spam 0.9651",
         "second model 0.9421 · gap 0.0096 · no tie-breaker needed"],
        fill=PURPLE, ts=12.5, ls=10.6)
    box(s, 850, 216, 230, 116, "Probability calibration",
        ["temperature scaling on validation logits",
         "InfoXLM: T = 1.7135 toxic · 1.9733 spam",
         "ECE falls: toxic 0.0635 → 0.0271",
         "spam 0.082 → 0.065"],
        fill=YELLOW, ts=12.5, ls=10.3)

    box(s, 40, 390, 470, 130, "Selected model — InfoXLM-base",
        ["version 2026-12-18-infoxlm-base-v2",
         "calibrated probabilities + two-label head",
         "trained on 98,700 rows; best epoch 5, val loss 0.1460",
         "epoch 5 = step 15,425; 7 epochs, 21,595 steps",
         "362.3 minutes total on two Kaggle T4 GPUs"],
        fill=GREEN, ts=13, ls=10.8)
    box(s, 560, 390, 250, 112, "Export and parity check",
        ["model weights + tokenizer + metadata",
         "calibrated scoring report",
         "max absolute logit difference 0.0000187",
         "between export and served model"],
        fill=BLUE, ts=12.5, ls=10.8)
    box(s, 850, 390, 230, 112, "Served system",
        ["worker loads model once on GPU / CPU",
         "new tenant policies seeded with the",
         "calibrated thresholds",
         "offline evaluation uses default policy"],
        fill=PINK, ts=12.5, ls=10.6)

    arrow(s, [(290, 100), (360, 100)], "train", lx=325, ly=93)
    arrow(s, [(790, 100), (850, 100)], "logits", lx=820, ly=93)
    arrow(s, [(720, 168), (720, 188), (965, 188), (965, 216)],
          "fit on validation logits", lx=845, ly=182)
    arrow(s, [(850, 274), (790, 274)])
    arrow(s, [(575, 332), (575, 360), (275, 360), (275, 390)],
          "selected model", lx=420, ly=354)
    arrow(s, [(510, 446), (560, 446)])
    arrow(s, [(810, 446), (850, 446)])

    s.text(40, 552,
           "The test split is used only for the final comparison and reporting; thresholds and calibration come from the validation split.",
           size=11, fill="#4B5563")
    s.text(40, 574,
           "All four models use the same split and training pipeline. Only InfoXLM-base is exported and served in this report.",
           size=11, fill="#4B5563")
    s.text(40, 596,
           "Base default policy thresholds (0.60 / 0.95) are used for the offline evaluation in Chapter 4; new tenants start from the calibrated thresholds.",
           size=11, fill="#4B5563")
    save("training_calibration", s.render(defs()))


# ---------------------------------------------------------------------------
# Figure 3.11 in the chapter: API groups and screen map
# ---------------------------------------------------------------------------

def queue_failure_flow() -> None:
    W, H = 1100, 850
    s = SVG(W, H)

    # A. event queue
    s.rect(30, 24, 1040, 344, fill="#F7FAF7", stroke="#7FB58B", sw=1.2)
    s.text(44, 48, "A. Event queue — pipeline loop", size=13.5, weight="bold")
    box(s, 70, 96, 170, 64, "queued", ["waiting for a claim"], fill=BLUE, ts=13)
    box(s, 300, 96, 220, 64, "processing", ["claimed by one worker"], fill=YELLOW, ts=13)
    box(s, 620, 96, 180, 64, "done", ["decision persisted"], fill=GREEN, ts=13)
    box(s, 890, 96, 160, 64, "failed", ["attempts ≥ 3"], fill=ORANGE, ts=13)

    box(s, 70, 232, 440, 100, "Model error inside a batch",
        ["a model error removes scores for all surviving events in the batch",
         "phone/URL evidence → REVIEW in degraded mode; decisions still persisted"],
        fill=GREY, ts=11.8, ls=10.3)
    box(s, 620, 210, 430, 112, "Claim rule",
        ["queued, or processing for more than 2 minutes",
         "oldest received first · rows locked by another worker are skipped",
         "limit batch size 32 · idle sleep 200 ms"],
        fill=BLUE, ts=11.8, ls=10.5)

    arrow(s, [(240, 128), (300, 128)])
    s.text(270, 118, "claim batch", size=9.5, anchor="middle")
    arrow(s, [(520, 128), (620, 128)])
    s.text(570, 116, "commit per event", size=9.5, anchor="middle")
    arrow(s, [(340, 160), (340, 232)])
    s.text(332, 202, "model error", size=9.5, anchor="end")
    arrow(s, [(480, 160), (480, 178), (970, 178), (970, 160)])
    s.text(750, 171, "failure and attempts ≥ 3", size=9.3, anchor="middle")
    arrow(s, [(300, 142), (272, 142), (272, 200), (155, 200), (155, 160)])
    s.text(214, 192, "failure and attempts < 3", size=9.0, anchor="middle")
    arrow(s, [(380, 96), (380, 68), (470, 68), (470, 96)], dashed=True)
    s.text(478, 72, "stale lock older than 2 min is reclaimed", size=9.8, anchor="start")
    s.text(44, 356,
           "A worker crash leaves status processing; the lock timeout lets another worker claim the batch again.",
           size=10.5, fill="#4B5563")

    # B. action outbox
    s.rect(30, 386, 1040, 236, fill="#FFF9F5", stroke="#D98E2B", sw=1.2)
    s.text(44, 410, "B. Action outbox — actions loop", size=13.5, weight="bold")
    box(s, 70, 456, 200, 60, "pending", ["retry time reached"], fill=BLUE, ts=12.5)
    box(s, 420, 456, 240, 60, "done", ["visibility updated on success"], fill=GREEN, ts=12.5)
    box(s, 820, 456, 190, 60, "failed", ["final error stored"], fill=ORANGE, ts=12.5)
    arrow(s, [(270, 486), (420, 486)], "adapter succeeds", lx=345, ly=478)
    arrow(s, [(135, 456), (135, 432), (235, 432), (235, 456)])
    s.text(248, 436,
           "retryable failure and attempts < 5: backoff 30 s, 2 min, 10 min, 1 h",
           size=10.2)
    arrow(s, [(170, 516), (170, 566), (900, 566), (900, 516)],
          "permanent failure or fifth failed attempt", lx=535, ly=560)
    s.text(44, 602,
           "A pending hide cancelled by a matching keep override becomes done with the error note 'cancelled by moderator keep' before any store call.",
           size=10.4, fill="#4B5563")

    # C. poller health
    s.rect(30, 642, 1040, 156, fill="#F7F8FC", stroke="#8C96A5", sw=1.2)
    s.text(44, 666, "C. Store channel health — poller loop", size=13.5, weight="bold")
    box(s, 70, 692, 220, 58, "channel active", ["polled every 15 s by default"], fill=GREEN, ts=12.5)
    box(s, 450, 692, 260, 58, "channel paused (error state)",
        ["automatic polling stops for this channel"], fill=ORANGE, ts=12.5, ls=10.5)
    arrow(s, [(290, 721), (450, 721)], "5 failed polls in a row", lx=370, ly=714, size=9.3)
    s.text(750, 710, "Generic webhook retries run in the action outbox;", size=10.4,
           fill="#4B5563")
    s.text(750, 728, "poller failures only pause the affected channel.", size=10.4,
           fill="#4B5563")
    s.text(750, 746, "A healthy channel keeps its own schedule.", size=10.4,
           fill="#4B5563")
    s.text(44, 830,
           "Every failure path keeps the event or action recoverable except after the final attempt; the last error is stored for diagnosis.",
           size=10.8, fill="#4B5563")
    save("queue_failure_flow", s.render(defs()))


def api_screen_map() -> None:
    W, H = 1120, 770
    s = SVG(W, H)

    s.rect(30, 30, 525, 716, fill="#F4FAF4", stroke="#4C9A5B", sw=1.3)
    s.text(46, 56, "API process — 10 endpoint groups (FastAPI, /v1)", size=14,
           weight="bold")
    s.text(46, 75, "JWT for dashboard users; tenant API key for ingestion.", size=11,
           fill="#4B5563")

    api_groups = [
        ("Health and authentication", "/health · /v1/auth/login · /v1/auth/me", "public / JWT"),
        ("Ingestion", "POST /v1/events · POST /v1/events/batch (≤ 100)", "API key"),
        ("Events and queue", "GET /v1/events · /{id} · GET /v1/queue", "JWT"),
        ("Feedback", "POST /v1/events/{id}/feedback · POST /v1/queue/bulk", "owner / moderator"),
        ("Statistics", "GET /v1/stats/overview · GET /v1/stats/layers", "JWT"),
        ("Policy and rules", "GET / PUT /v1/policy · /simulate · CRUD /v1/rules", "owner; moderator read"),
        ("Channels and keys", "CRUD /v1/channels · /test · CRUD /v1/api-keys", "owner"),
        ("Users and tenants", "CRUD /v1/users · GET / POST /v1/tenants", "owner / admin"),
        ("Audit and dry-run", "POST /v1/audit · GET /{id} · GET /download · POST /v1/dry-run", "owner / moderator"),
        ("System", "GET /v1/system/model", "owner / admin"),
    ]
    for i, (name, endpoints, role) in enumerate(api_groups):
        y = 94 + i * 63
        s.rect(46, y, 493, 53, fill="#FFFFFF", stroke="#7FB58B", rx=6, sw=1.1)
        s.text(58, y + 18, name, size=11.8, weight="bold")
        s.text(58, y + 35, endpoints, size=9.8, fill="#374151")
        s.text(528, y + 20, role, size=9.6, fill="#6B7280", anchor="end")

    s.rect(590, 30, 500, 716, fill="#F5F8FD", stroke="#4A7DBD", sw=1.3)
    s.text(606, 56, "Dashboard — 9 screens + login (React SPA)", size=14, weight="bold")
    s.text(606, 75, "Navigation is filtered by role; the API enforces the same permissions.",
           size=11, fill="#4B5563")
    screens = [
        ("Login", "all users", "/login", "email + password → JWT"),
        ("Overview", "owner, moderator", "/", "7-day cards, charts, alerts"),
        ("Review queue", "owner, moderator", "/queue", "needs-review + auto-hidden, detail drawer"),
        ("Decisions", "owner, moderator", "/events", "filtered decision log, CSV export"),
        ("Policy & rules", "owner", "/policy", "mode, thresholds, guards, rules, preview"),
        ("Audit", "owner, moderator", "/audit", "CSV upload, progress, summary, download"),
        ("Playground", "owner, moderator", "/playground", "dry-run text with pipeline trace"),
        ("Integrations", "owner", "/integrations", "channels, test button, API keys"),
        ("Team", "owner, admin", "/team", "owner: users; admin: tenants"),
        ("System", "owner, admin", "/system", "model status, device, thresholds, queue"),
    ]
    for i, (name, roles, route, desc) in enumerate(screens):
        y = 94 + i * 63
        s.rect(606, y, 468, 53, fill="#FFFFFF", stroke="#7EA6D6", rx=6, sw=1.1)
        s.text(618, y + 18, name, size=11.8, weight="bold")
        s.text(618, y + 35, desc, size=9.8, fill="#374151")
        s.text(1062, y + 20, roles, size=9.5, fill="#6B7280", anchor="end")
        s.text(1062, y + 36, route, size=9.3, fill="#9CA3AF", anchor="end")

    # middle arrow
    arrow(s, [(555, 388), (590, 388)])
    arrow(s, [(590, 412), (555, 412)])
    s.text(572, 378, "REST", size=9.5, anchor="middle", fill="#6B7280")
    s.text(572, 428, "JSON", size=9.5, anchor="middle", fill="#6B7280")

    save("api_screen_map", s.render(defs()))


if __name__ == "__main__":
    deployment()
    backend_components()
    moderation_sequence()
    pipeline_flow()
    lifecycle_states()
    data_pipeline()
    training_calibration()
    api_screen_map()
    queue_failure_flow()
