# 11 — Demo script and report mapping

## 10-minute demo script
1. **Problem** (1 min): show a storefront product page flooded with phone-number spam and a harsh-but-legit complaint.
2. **Setup** (1 min): dashboard → Integrations shows the WooCommerce channel connected; policy in `Active` mode.
3. **Live flow** (3 min): run `woo_seed_reviews.py --rate 3`; refresh storefront; spam/toxic reviews disappear; Overview updates; open the Review queue: borderline items stay visible; open one item → drawer shows scores, thresholds, reasons, highlighted words.
4. **Safety** (1 min): a rating-1 harsh review is **not** auto-hidden (low-rating guard) and is queued for review; moderator clicks *Keep*; an identical review later is not flagged (override memory).
5. **Evasion** (1 min): Playground with `0 9 0 1 2 3 4 5 6 7`, accent-stripped and leetspeak variants → trace shows L0/L1 catching them.
6. **Audit** (1 min): upload a CSV of old comments → report with counts and estimated time saved.
7. **Evidence** (2 min): show `reports/eval_*.md` (auto-hide precision, ablation table, robustness drop) and the load-test numbers.

## What to collect for the startup report
- Interviews/pilot notes (outside this repo); use **audit mode** output on a real shop's exported comments as pilot evidence (spam/toxic share, hours saved estimate — state the 10 s/item assumption).
- Unit economics: measured events/s and GPU/CPU cost → cost per 1 000 events (state hardware and assumptions).
- Differentiators to claim (all implemented): layered cascade with measured % resolved before the model; asymmetric safety (never auto-hide harsh-but-legit reviews); per-shop policy and rules; explanations; moderator feedback loop and override memory; evasion robustness test.

## Report chapter mapping
| Report section | Source in repo |
|---|---|
| Problem & market | human research |
| Solution & architecture | README, docs/02, 03 |
| Data & labeling | data pipeline report |
| Model & training | notebook, `models/current/model_meta.json`, `calibration_report.json` |
| Evaluation | `reports/eval_*`, ablation table |
| Performance | `reports/loadtest_*`, `benchmark` output |
| Integration | docs/06, demo store |
| Limitations & ethics | `reports/LIMITATIONS.md` |

## Limitations to state honestly (put in `reports/LIMITATIONS.md`)
Test data are public datasets plus a small gold set, not production traffic; precision/recall depend on prevalence; ViSpamReviews' spam definition differs from phone/link spam; reviewer-level behaviour signals are only author-hash + time window; WooCommerce is the only live adapter; manual status changes made in the store admin are not synced back; explanations show model sensitivity not causality; the local demo is not a scaled deployment.
