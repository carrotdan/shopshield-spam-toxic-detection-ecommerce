# GRADUATION REPORT PLAN — ShopShield AI

> Based on `structure.md` (Part I of the guideline) and **real** evidence in the repo.
> Rule: every number, table name and endpoint comes from the repo or a cited source. Missing data is marked **[TO BE ADDED]** — nothing is invented.
> **Language decision: the report and all planning files are written entirely in English.** (The source guideline docx is Vietnamese; `structure.md` is its English working translation.)
> **Style rules: read `WRITING_STYLE.md` before writing or editing any chapter.** Every table and figure must have a numbered caption (table caption above, figure caption below) and be cited in the prose before it appears.

## 0. Confirmed information

### Final model and M9 evidence (updated 19 December 2026)

- **Final model: InfoXLM-base** (`microsoft/infoxlm-base`, version `2026-12-18-infoxlm-base-v2`), chosen by `dataset-prepare/compare_models.py` from four models on the balanced unified test set (macro F1 0.9517, 0.0096 above the second model XLM-RoBERTa-base). Evidence: `dataset-prepare/model_result/FULL_RESULTS.md`, `comparison/comparison_report.md`, `summary.json`.
- **Training data and selection** are now written in Chapter 3 section 3.6.5 (from `dataset-prepare/dataset_unified/report.md`, `manifest.json`, `infoxlm-base-v2.ipynb`, `history_infoxlm-base/training_history.json`, `model_result/`).
- **M9 outputs for the final model:** `reports/eval_2026-12-18.md/.json`, `reports/errors_2026-12-18.csv` (100 rows), `reports/benchmark_2026-12-19.md` (512 texts, GPU rerun), `reports/loadtest_2026-12-19.md` (20/50/100 req/s, GPU worker, `EXPLAIN_MAX_BACKLOG=50`), `reports/safety_gold_v2_2026-12-19.md/.json` (separate safety evaluation on legitimate criticism, vi/en), `reports/LIMITATIONS.md`. Earlier performance runs (`benchmark_2026-12-18.md`, `loadtest_2026-12-18.md`) and the XLM-RoBERTa outputs (`eval_2026-12-16.*`, `errors_2026-12-16.csv`, `benchmark_2026-12-17.md`, `loadtest_2026-12-18_xlm-roberta.md`) are kept as history.
- **Chapter 3 and Chapter 4 drafts are updated to the final model and current M9 numbers.**

| Field | Value |
|---|---|
| Thesis title | ShopShield AI: An Automated System for Filtering Spam and Toxic Content in E-commerce |
| Student | Nguyễn Xuân Phúc |
| Student ID | 22AD038 |
| Supervisor | ThS. Nguyễn Ngọc Huyền Trân |
| Report language | English |
| School / faculty / class / academic year | **[TO BE ADDED]** |

## 1. Current status of available evidence

### 1.1. Real evidence in the repo (ready to use)

| Repo source | Content for the report | Status |
|---|---|---|
| `README.md` | Product overview, M0–M8 features, run commands, demo | Ready |
| `specs/docs/01`–`08` | Problem, architecture, moderation pipeline, ML serving, data/API, integrations, dashboard, security/privacy | Ready |
| `specs/docs/09`, `11` | Evaluation plan, demo script, report mapping, known limitations | Ready |
| `reports/eval_2026-12-18.md` / `.json` | Precision/recall (model-only and system-level), PR-AUC, ECE, ablation, layer attribution, per-source for the final InfoXLM model | Ready (see warning in §4) |
| `reports/safety_gold_v2_2026-12-19.md` / `.json` | Safety on legitimate criticism (false-hide and false-review rates with Wilson CI) under production and default policies for `vi` and `en` | Ready (separate v2 set) |
| `reports/benchmark_2026-12-19.md` | Throughput/latency of InfoXLM on GPU RTX 3050 Ti; dynamic padding vs one-by-one (current rerun; 18 Dec kept as history) | Ready |
| `reports/loadtest_2026-12-19.md` | Load test at 20/50/100 req/s, ingest latency, backlog, errors (final model, GPU worker, `EXPLAIN_MAX_BACKLOG=50`) | Ready (see §4) |
| `reports/errors_2026-12-18.csv` | FP/FN error rows for analysis (100 rows) | Ready for analysis |
| `reports/LIMITATIONS.md` | Known limitations from docs/11 and the final-model findings | Ready |
| `dataset-prepare/` | Unified dataset, training notebooks, 4-model comparison, exported InfoXLM | Ready |
| `docs/DECISIONS.md` | Technical decision log, deviations from spec and reasons | Ready |
| `reports/review/CODE_AUDIT_M0_M8.md` | Code audit result | Ready |
| `models/current/model_meta.json` | Final model InfoXLM-base, multilabel2, calibrated thresholds, split_id, known_issues | Ready |
| `dataset-prepare/infoxlm-base-v2.ipynb` | Training notebook (dataset, process, config) | Read; summarised in Chapter 3 section 3.6.5 |
| `backend/` | FastAPI source, worker, pipeline, 18 golden cases, tests | Ready |
| `frontend/` | React + Vite + TS + Tailwind dashboard, 9 screens | Ready (screenshots still needed) |
| `infra/woo-demo/` | Docker demo with WordPress + WooCommerce and seed scripts | Ready |
| `data/test_v1.csv`, `val_v1.csv` | Evaluation and validation data (14,497 test rows) | Ready |
| `backend/scripts/*` | `eval_offline.py`, `benchmark.py`, `loadtest.py`, `export_feedback.py`, `simulate.py`, audit | Ready |
| `final_reports/RESEARCH_NOTES.md` | Market data, fake-review evidence, Vietnamese law, competitor analysis with URLs | Ready for user review |

### 1.2. Not yet available — must come from the author or later work

| Item | Used for | Status / decision |
|---|---|---|
| Market data with citations | Chapter 1, Chapter 2 | **Done** — see `RESEARCH_NOTES.md` (needs user review) |
| Competitor analysis | Chapter 2 (SWOT/PESTEL/Porter) | **Done** — see `RESEARCH_NOTES.md` (public sources only) |
| User feedback / interviews | Chapter 1, Chapter 4 | **Not available.** State honestly in Chapter 4 and list as a limitation in Chapter 5. No fake feedback. |
| Re-evaluation on an independent split | Chapter 4, Chapter 5 | **Not done for now.** Keep the honest split-mismatch disclosure as a limitation; list independent re-evaluation as future work. |
| Audit mode on a real shop's comment data | Chapter 4 (case study) | Optional; use the WooCommerce demo case study if no real shop data is available. |
| Business model numbers: revenue, cost, price, staffing | Chapter 4 (Business Model Canvas / Lean Startup) | **Open question** for the user: (A) present a clearly labelled proposed-assumption model with public infrastructure prices cited, or (B) leave `[TO BE ADDED]` placeholders in the financial part. Recommendation: A with assumptions labelled. |
| `reports/LIMITATIONS.md` | Chapter 5 | Does not exist yet; `specs/docs/11` already lists content to write. |
| Architecture diagrams (Nhóm A, 11 figures) | Chapter 3 | **Done** — 11 figures in `final_reports/draft/figures/` (SVG + PNG), generated by `make_diagrams.py` (Figures 3.1, 3.6) and `make_ch3_diagrams.py` (the other nine); figure numbers, captions and prose references are in Chapter 3. |
| Dashboard screenshots | Chapter 3, Chapter 4 | The author will capture them from the running app. |

## 2. Writing order

Principle: **write sections with strong evidence first; sections that need research or user input later; summary sections last.**

### Phase 0 — Preparation
1. Confirm remaining title-page fields: school, faculty, class, academic year.
2. ~~Read the training notebook and dataset files to extract the exact data/training process.~~ Done — final model InfoXLM-base; see Chapter 3 section 3.6.5.
3. Handle the two data warnings in §4 before quoting numbers.
4. Create `final_reports/draft/` with one file per chapter (see §5).
5. ~~Generate the architecture diagram and ERD~~ (done, see `draft/figures/`). The author captures the dashboard screenshots (screens: Overview, Review queue + drawer, Decisions, Policy, Audit, Playground, System).
6. User reviews `final_reports/RESEARCH_NOTES.md` before Chapter 2 is written.

### Phase 1 — Write now (no extra research needed)
- **Chapter 3. Product Design and Development** — **Draft done** (`draft/03_product_design.md`). Screenshot placeholders remain for the author.
- **Chapter 4** — **Draft done and style-reviewed** (`draft/04_deployment_business.md`, sections 4.1–4.4, subsections 4.2.1–4.2.10). Business part uses option A: illustrative assumptions plus cited public prices. Placeholders remain for screenshots, the demo case study, the manual label check of the 100 error cases, pilot results and hosting cost. Lessons from the style review are in `WRITING_STYLE.md` §9.
- **Chapter 5** — main results, limitations (from `specs/docs/11` + `known_issues` in `model_meta.json`), roadmap (from `specs/docs/01` P2, `specs/docs/10` M10).

### Phase 2 — Write after the research notes are approved
- **Chapter 2. Literature Review & Background** — APA references, market data, competitor analysis, SWOT/PESTEL/Porter, system requirements.
- **Chapter 1. Introduction** — write after Chapters 2–3 to align the narrative and reuse market data from Chapter 2.

### Phase 3 — Write after the business decision
- **Chapter 4 (business part)** — Done (Section 4.4). User feedback is stated as not collected yet, with the pilot plan.
- **Business model proposal** in Chapter 1 (specific objectives): direction only, no invented figures.

### Phase 4 — Write last
- **Executive summary** — 1 page, after the whole report is complete.
- **List of tables, list of figures, table of contents** — generate last.
- **Reference list (APA)** and **Appendices** — collect last.

## 3. Mapping of each section to repo sources

| Report section | Main source | Note |
|---|---|---|
| 1.1 Motivation | `specs/docs/01` + `RESEARCH_NOTES.md` §1–§3 | Problem: spam/phone numbers/links, toxic reviews, seeding behaviour, shop-owner needs |
| 1.2 Objectives | `specs/docs/01` (P0/P1/P2, D1–D12), `README.md` | General objective + 5 specific objectives matching the guideline |
| 1.3 Target users and scope | `specs/docs/01` (Users and roles, Non-goals), `specs/docs/02` | Async post-publish; hide/restore only, never delete |
| 1.4 Practical significance | `specs/docs/01`, `specs/docs/11`, `RESEARCH_NOTES.md` §5 | Deployability, startup scalability; no invented claims |
| 2.1 Field overview | `RESEARCH_NOTES.md` §1, §4 | E-commerce trends, moderation technology, Vietnamese NLP |
| 2.2 Market and competitor analysis | `RESEARCH_NOTES.md` §3–§5; differentiators from `specs/docs/01`, `11` | Competitor tables, PESTEL/Porter/SWOT |
| 2.3 System requirements | `specs/docs/01` (P0/P1/P2), `08`, `09` | Functional and non-functional requirements (tenant isolation, text retention, latency) |
| 2.4 Background theory | `specs/docs/03` (pipeline, clean_text_v1, rules, decide), `04` (multilabel, calibration, explain), `02` (architecture, outbox, SKIP LOCKED) | Definitions: event, channel, policy, layer, override; SimHash, burst, occlusion, temperature scaling |
| 3.1 System architecture | `specs/docs/02` + diagram to draw | API does not load the model; one worker process with five loops; Postgres as queue |
| 3.2 Database / function / UI design | `backend/app/db/models.py`, migrations, `specs/docs/05`, `07`, `frontend/` | ERD to draw; main tables; dashboard screens |
| 3.3 Technology stack | `specs/docs/02` §Stack, `backend/pyproject.toml`, `frontend/package.json` | Python/FastAPI/SQLAlchemy/Postgres, torch/transformers, React/Vite/TS/Tailwind |
| 3.4 MVP | `README.md`, `docs/DECISIONS.md`, `reports/review/CODE_AUDIT_M0_M8.md` | M0–M8 complete; core features and key value |
| 4.1 Deployment results & demo | `infra/woo-demo/README.md`, screenshots, `specs/docs/11` demo script | Case study: WooCommerce hide/restore flow, audit CSV |
| 4.2 Testing and user feedback | **No real user feedback** | State explicitly: no real user testing was conducted; list in limitations |
| 4.3 Effectiveness analysis | `reports/eval_2026-12-18.md`, `benchmark_2026-12-19.md`, `loadtest_2026-12-19.md` | Auto-hide precision, catch rate, ablation, % resolved before model, latency, time saved (assumption `MANUAL_SECONDS_PER_ITEM = 10` stated openly) |
| 4.4 Startup and commercialisation | `specs/docs/11` + `RESEARCH_NOTES.md` §4–§5 + business assumptions (option A chosen) | Lean Startup hypotheses, Business Model Canvas, assumed package prices; all assumptions labelled |
| 5.1 Main results & innovation value | summary of Chapters 3–4 | |
| 5.2 Limitations | `specs/docs/11` Limitations + `model_meta.json` known_issues + split mismatch + load test + no user feedback | State limitations directly |
| 5.3 Recommendations & roadmap | `specs/docs/01` P2, `specs/docs/10` M10 | Semantic layer, local LLM resolver, ONNX/CPU, more adapters, independent evaluation |

## 4. Two data warnings to handle before writing (do not ignore)

1. **Split identifier warning in `reports/eval_2026-12-18.md`**: the test CSV has `split_id = v2-unified-balanced-seed42`, the same as the model's `data_split_id`. The report printed a WARNING and ran with `--allow-mismatch`. Decision for now: **do not re-evaluate**; disclose clearly in Chapter 4/5 and `reports/LIMITATIONS.md` that the evaluation is on the group-disjoint official test split of the same dataset build, that the shared identifier is a limitation, and that an independent re-evaluation is future work. Do not call these numbers a "production estimate".
2. **Load test result (final model, 19 Dec 2026, `EXPLAIN_MAX_BACKLOG=50`)**: at 20/50/100 req/s all events were accepted and processed with 0 errors and 0 HTTP 429 responses; maximum backlog was 35/106/150 events; sustained throughput was 18.8/45.4/90.6 ev/s. End-to-end p95 was 1,654.7/1,948.6/1,367.0 ms (p50 781.0/1,232.2/851.0 ms), below the 3,000 ms target at all three rates. State the configuration honestly: the 50-event guard skips advisory occlusion explanations under high backlog without changing decisions or detection metrics, and the default 200 still misses the target at 50 and 100 req/s. Profiling is complete and identified synchronous occlusion explanations as the main worker cost; the older 18 Dec run with default 200 and the earlier XLM-RoBERTa load test are kept as history.

## 5. Proposed draft folder layout

```
final_reports/
  structure.md          # created — English working translation of Part I
  REPORT_PLAN.md        # this file
  RESEARCH_NOTES.md     # created — market + competitor research with sources
  draft/
    00_title_and_toc.md
    01_introduction.md          # Chapter 1
    02_literature_review.md     # Chapter 2
    03_product_design.md        # Chapter 3
    04_deployment_business.md   # Chapter 4
    05_conclusion_roadmap.md    # Chapter 5
    06_references_apa.md
    07_appendices.md
    08_executive_summary.md
    figures/                    # screenshots, diagrams
```

### Conventions for each draft file
- Use the numbering style `1.1.1`, `1.1.2` as the guideline requires.
- Every number cites its source: report file name + date + run condition (GPU/CPU).
- Missing data is marked `**[TO BE ADDED: ...]**`.
- Do not include personal data, real emails or real phone numbers.
- Keep the total ≤ 100 pages; Chapter 4 is limited to ≤ 5 pages, so detailed technical material belongs in Chapter 3 and appendices.
- The report must be written entirely in English.

## 6. Pre-start checklist

- [x] Confirm thesis title, student name, student ID, supervisor.
- [ ] Confirm school, faculty, class, academic year for the title page.
- [x] Decide report language: English.
- [x] Decide user feedback: none yet — state honestly.
- [x] Decide split re-evaluation: not now — keep the limitation note.
- [ ] Review `RESEARCH_NOTES.md` and approve it for Chapter 2.
- [ ] Choose option A or B for the business model numbers.
- [x] Architecture diagram and ERD generated (`draft/figures/`).
- [ ] Author captures dashboard screenshots.
