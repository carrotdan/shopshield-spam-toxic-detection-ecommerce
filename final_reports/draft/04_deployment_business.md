# Chapter 4. Deployment and Business Models

This chapter reports how the finished system was deployed and tested, and evaluates its effectiveness. It also outlines the startup and commercialisation direction. The technical results refer to the final InfoXLM-base model, version 2026-12-18-infoxlm-base-v2. Missing information is marked **[TO BE ADDED]**.

## 4.1. Deployment Results

### 4.1.1. Deployment setup

The system uses the Docker Compose stack from Section 3.1.5: PostgreSQL 16, the FastAPI application, a model worker with an optional GPU configuration, and a web service for the dashboard. The WooCommerce demo store runs as a separate stack with MariaDB 11, WordPress with PHP 8.2 and WooCommerce.

The deployment was checked on 18 December 2026. The health endpoint returned a successful response, and the database was reachable. After NVIDIA Container Toolkit version 1.20.3 was installed and Docker was restarted, the GPU worker started. Inside the container, PyTorch 2.15.0 with CUDA 13.2 found the NVIDIA GeForce RTX 3050 Ti Laptop GPU with 4 GB of memory. CUDA is the NVIDIA interface that lets PyTorch run code on a GPU. The worker log confirmed that model version 2026-12-18-infoxlm-base-v2 was loaded on the GPU. The system status endpoint reported status *ok* with the calibrated thresholds: toxic review 0.68 and hide 0.91, spam review 0.50 and hide 0.83. The GPU worker ran alone, so the model was loaded once.

The evaluation and benchmark results in this chapter were measured on a machine with Linux on x86-64, Python 3.12.3 and the same RTX 3050 Ti Laptop GPU with 4 GB of memory.

### 4.1.2. Demo and usage case study

The demonstration follows one complete moderation cycle on the local WooCommerce store. Reviews are first seeded into the store, including spam with phone numbers or links, toxic comments and normal reviews. The worker polls the store, runs the layered pipeline and records a decision for every review. On the storefront, reviews that receive a hide decision are no longer visible, while normal reviews stay visible. On the dashboard, the auto-hidden list shows the hidden reviews, and the detail drawer shows the scores, reasons and highlighted influential words. The demonstration then shows a harsh but legitimate low-rating review kept for human review instead of being hidden. It also shows a moderator restoring a hidden review, the policy impact preview, and the audit screen on a CSV file.

**[TO BE ADDED: end-to-end demo evidence (screenshots of the storefront before and after hiding a review, the Review queue, the detail drawer, the Overview screen, the Playground and the Audit screen).]**
**[TO BE ADDED: real-shop case study in audit mode (a shop's exported comments, counts and time-saved estimate); optional, the demo store can be used if no real data is available.]**

## 4.2. Testing and Evaluation

### 4.2.1. Evaluation setup and data warning 1

The offline evaluation ran on 18 December 2026 on the model's balanced test export of 12,339 reviews. It used the deployed InfoXLM-base model and the default policy, with review threshold 0.60 and hide threshold 0.95 for both labels and active mode. The pipeline ran normalisation, the rules layer with an empty tenant rule set, the model and the decision function. The duplicate and burst layer was not exercised, because test rows have no author information. The calibrated thresholds that new tenants receive, reported in Section 4.1.1, are different and are not the thresholds of this evaluation.

> **Data warning 1 — split identifier warning.** The test file and the model carry the same split identifier, v2-unified-balanced-seed42. The leakage guard of the evaluation script stopped the first run, and the report was produced with the explicit --allow-mismatch override, which prints a warning in the report header. The test split is the group-disjoint held-out split of the same dataset build, with zero exact-text and zero group overlap with the training and validation sets. However, because the identifier is shared, the harness cannot rule out possible leakage on its own. An independent re-evaluation on a new split is future work. These numbers are therefore **not** production estimates.

Dataset prevalence also differs from production. Every rate is shown together with its counts, and the headline numbers use only Vietnamese rows with human or weak labels: 4,888 items, excluding synthetic and foreign rows. All-language numbers over 12,339 items, such as a review rate of 66.9% and spam auto-hide precision of 99.7%, are shown only for reference because English and synthetic rows inflate them. The test set is balanced with one third clean, one third toxic-only and one third spam-only, which differs from the mix of a real shop.

### 4.2.2. Model-only quality

Model-only evaluation isolates the classifier from the rules and the decision function. Table 4.1 shows the model-only quality on the 4,888 Vietnamese real rows, using the default policy thresholds. The positives are 2,082 toxic reviews out of 3,027 rows with a known toxic label, and 736 spam reviews out of 1,107 rows with a known spam label. Precision is the share of predicted positives that are correct, and recall is the share of real positives that are found.

*Table 4.1. Model-only metrics on Vietnamese real rows.*

| Label | Threshold | True positives | False positives | False negatives | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|
| Toxic | Review | 1,912 | 154 | 170 | 92.5% | 91.8% |
| Toxic | Hide | 1,128 | 7 | 954 | 99.4% | 54.2% |
| Spam | Review | 618 | 52 | 118 | 92.2% | 84.0% |
| Spam | Hide | 307 | 1 | 429 | 99.7% | 41.7% |

For the calibrated model, the precision–recall area under the curve is 0.977 for toxic and 0.966 for spam. This value summarises precision and recall over all possible thresholds. The expected calibration error is 0.028 for toxic and 0.054 for spam; it measures the average gap between a predicted probability and the observed frequency. Predicted probabilities are therefore close to observed frequencies and can be compared directly with policy thresholds.

The four candidates and the final model were selected in Section 3.6.5, and Table 3.13 and Figures 3.15 and 3.16 report that comparison and the training curves. This section evaluates the deployed system on the Vietnamese real rows.

Figure 4.1 shows the model-only confusion matrices for InfoXLM-base at the review threshold. A confusion matrix counts correct and wrong predictions for each true class. Panel (a) uses the 3,027 toxic rows with a known label, and panel (b) uses the 1,107 spam rows with a known label. The counts come from the offline evaluation report dated 18 December 2026.

![Figure 4.1. Model-only confusion matrices of InfoXLM-base at the review threshold on the Vietnamese real rows: (a) toxic; (b) spam](figures/fig4_1_confusion_matrices.png)

*Figure 4.1. Model-only confusion matrices of InfoXLM-base at the review threshold on the Vietnamese real rows: (a) toxic; (b) spam.*

Panel (a) shows 1,912 true positives, 170 false negatives and 154 false positives for toxic. Panel (b) shows 618 true positives, 118 false negatives and 52 false positives for spam. Both matrices have more false negatives than false positives, which matches the higher precision than recall in Table 4.1. The matrices also show 791 true negatives for toxic and 319 true negatives for spam.

### 4.2.3. System-level decisions and workload

At the system level, a hide decision is treated as a positive prediction. The catch measure counts both hide and review decisions, because a review decision sends the item to a human instead of letting it pass unseen. Table 4.2 shows the results. Normal pass-through, meaning the share of clean items approved automatically, is 81.1% for toxic and 86.0% for spam.

*Table 4.2. System-level decisions on Vietnamese real rows.*

| Label | Measure | True positives | False positives | False negatives | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|
| Toxic | Auto-hide | 1,128 | 8 | 954 | 99.3% | 54.2% |
| Toxic | Catch (hide and review) | 1,918 | 179 | 164 | 91.5% | 92.1% |
| Spam | Auto-hide | 312 | 2 | 424 | 99.4% | 42.4% |
| Spam | Catch (hide and review) | 620 | 52 | 116 | 92.3% | 84.2% |

The workload on the 4,888 headline items is 2,078 approve decisions, or 42.5%; 1,358 review decisions, or 27.8%; and 1,452 hide decisions, or 29.7%. The review rate, which counts review plus hide, is 57.5%. This is above the design target of at most 15%. The design target for auto-hide precision is at least 98%, and both labels meet it under data warning 1, with 99.3% for toxic and 99.4% for spam. Figure 4.2(a) shows these counts as a bar chart.

Layer attribution shows that 0.3% of items were resolved before the model: 14 items by the empty-text check and 4,874 items by the model. Most items reach the model because the test set has no tenant rules, no overrides, no duplicates or bursts, and very little empty text.

### 4.2.4. Contribution of the pipeline layers

To measure the contribution of the rules layer, the evaluation was also run with rules only, with the model only, and with the full pipeline. Table 4.3 shows the results. Rules alone catch little: the tenant rule set is empty, so only the built-in contact checks can fire. The model-only and full pipelines are close: contact evidence adds a small gain in spam catch recall and a small loss in spam auto-hide precision.

*Table 4.3. Contribution of the pipeline layers on Vietnamese real rows.*

| Setup | Spam auto-hide precision | Spam auto-hide recall | Spam catch recall | Toxic auto-hide precision | Toxic catch recall |
|---|---:|---:|---:|---:|---:|
| Rules only | 0.0% | 0.0% | 3.5% | 0.0% | 0.1% |
| Model only | 99.7% | 41.9% | 84.0% | 99.3% | 92.1% |
| Rules and model (full pipeline) | 99.4% | 42.4% | 84.2% | 99.3% | 92.1% |

Table 4.3 shows that the rules layer adds little on this test set because no tenant rules were configured. Contact evidence raises spam catch recall by 0.2 percentage points, from 84.0% to 84.2%, and lowers spam auto-hide precision by 0.3 points, from 99.7% to 99.4%. Toxic catch recall is unchanged at 92.1%. Tenant-specific rules therefore have no effect in this evaluation; the small differences come from the built-in contact checks.

### 4.2.5. Error analysis

The evaluation saved 100 error cases for manual review: for toxic, 30 false negatives and 28 false positives; for spam, 30 false negatives and 12 false positives. Missed positives are more frequent than false alarms for both labels, which matches the high precision and lower recall in Table 4.2. **[TO BE ADDED: summary of the manual review — which labels are wrong, the main error themes such as language mixing, sarcasm or off-topic promotion, and the actions taken.]**

Figure 4.2 shows the decision workload from Section 4.2.3 and the 100 saved error cases. Panel (a) plots the three decision counts, and panel (b) groups the error cases by label and type. The error counts come from the saved error-case list of the evaluation.

![Figure 4.2. Decision workload and saved error cases on the Vietnamese real rows: (a) decision counts; (b) error cases by label and type](figures/fig4_2_workload_errors.png)

*Figure 4.2. Decision workload and saved error cases on the Vietnamese real rows: (a) decision counts; (b) error cases by label and type.*

Panel (b) shows 30 false negatives and 28 false positives for toxic, and 30 false negatives and 12 false positives for spam. Missed positives are more frequent than false alarms for both labels, which matches the higher precision than recall in Table 4.2. Panel (a) shows that approve is the most common decision at 42.5% of items, while review and hide together account for 57.5%.

### 4.2.6. Model inference benchmark

Inference speed was measured on 18 December 2026 with 512 texts, batching in groups of 16 and 32 texts, and a peak GPU memory of 1,139 MiB. Dynamic padding means that each batch is padded only to the length of its longest text. Table 4.4 compares dynamic padding with batching against processing texts one by one.

*Table 4.4. Inference benchmark of InfoXLM-base on the RTX 3050 Ti Laptop GPU.*

| Batch size | Mode | Texts per second | Tokens per second | Median latency (ms) | 95th percentile (ms) | 99th percentile (ms) |
|---:|---|---:|---:|---:|---:|---:|
| 16 | Dynamic padding | 640.7 | 10,857.6 | 18.9 | 32.7 | 131.2 |
| 16 | One by one | 95.0 | 1,610.6 | 167.4 | 181.6 | 191.9 |
| 32 | Dynamic padding | 858.4 | 14,546.8 | 33.9 | 52.3 | 64.0 |
| 32 | One by one | 96.1 | 1,628.8 | 328.8 | 366.0 | 390.1 |

Dynamic padding with batching gives about 6.7 times the throughput of one-by-one calls at batch size 16 and 8.9 times at batch size 32. The design target for the model forward pass is a 95th-percentile latency of at most 60 ms per batch for a typical review of about 60 tokens. It is met at both batch sizes, with 32.7 ms at batch size 16 and 52.3 ms at batch size 32. Figure 4.3(a) compares the throughput values with one-by-one calls. This result supports batched inference in the worker, because the model forward pass stays within the latency target at both batch sizes.

### 4.2.7. Load test and data warning 2

The load test on 18 December 2026 sent events from the test set to the local API with the final model on the GPU worker. It used three offered rates, 20, 50 and 100 requests per second, for 15 seconds each. Table 4.5 shows the results. All 300, 750 and 1,500 sent events were accepted and processed. Figure 4.3(b) plots the end-to-end 95th-percentile latency from Table 4.5 against the 3,000 ms target.

*Table 4.5. Load test results with the final model on the GPU worker.*

| Offered rate (requests/s) | Processed | HTTP 429 | Errors | Maximum backlog | Sustained throughput (events/s) | Ingestion 95th percentile (ms) | End-to-end 95th percentile (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 300 | 0 | 0 | 43 | 18.8 | 15.5 | 1,788.0 |
| 50 | 750 | 0 | 0 | 248 | 33.2 | 15.5 | 7,144.8 |
| 100 | 1,500 | 0 | 0 | 311 | 66.2 | 30.5 | 5,917.1 |

Sustained throughput rises with the offered rate. The end-to-end 95th-percentile latency meets the 3,000 ms target at 20 requests per second and rises above it at 50 and 100 requests per second.

> **Data warning 2 — target met at 20 requests per second, not at higher rates.** All events were accepted and processed, with no errors and no HTTP 429 responses at any rate. Sustained worker throughput reached 66.2 events per second at the 100 requests-per-second stage, above the target of at least 50 events per second. During the send window the worker is slower than the offered rate, so the backlog grew to a maximum of 43, 248 and 311 events and drained after sending stopped. At 20 requests per second the end-to-end 95th percentile is **1,788.0 ms**, below the design target of at most 3,000 ms, and the median is 886.3 ms. At 50 and 100 requests per second the 95th percentile is 7,144.8 ms and 5,917.1 ms, above the target. The model alone handles 640.7 to 858.4 texts per second, so the bottleneck is outside the model forward pass. **[TO BE ADDED: profiling of the worker path to confirm the bottleneck, covering claiming, per-event processing, database writes, explanations and polling.]**

Figure 4.3 combines the inference benchmark with the load-test latency against their targets. Panel (a) uses the throughput values from Table 4.4, and panel (b) uses the end-to-end 95th-percentile latency from Table 4.5. The values come from the benchmark and load-test reports dated 18 December 2026.

![Figure 4.3. Model inference throughput and load-test latency against targets: (a) throughput by batch size; (b) end-to-end p95 latency by offered rate](figures/fig4_3_benchmark_loadtest.png)

*Figure 4.3. Model inference throughput and load-test latency against targets: (a) throughput by batch size; (b) end-to-end p95 latency by offered rate.*

Figure 4.3(a) shows that batching with dynamic padding gives 6.7 to 8.9 times the throughput of one-by-one calls. Figure 4.3(b) shows that end-to-end p95 latency is below the 3,000 ms target at 20 requests per second, with 1,788.0 ms, and above it at 50 and 100 requests per second, with 7,144.8 ms and 5,917.1 ms. The target is therefore met at 20 requests per second but not at the two higher rates. The gap at higher rates points to the worker path rather than the model forward pass.

### 4.2.8. User feedback and automated tests

No real user testing was conducted, so there is no user feedback to report. **[TO BE ADDED: user feedback or pilot interviews, if collected later.]**

Automated tests cover the 18 golden decision cases, normalisation cases, tenant isolation, the role matrix and feedback transitions. They also cover pipeline and worker behaviour, channel adapters with mocked external HTTP, audit mode, near-duplicate lookup and policy preview. A separate code audit recorded the defects found and fixed during development. The golden decision tests and the tenant isolation tests pass for this report.

## 4.3. Effectiveness Analysis

### 4.3.1. Accuracy gain

Under data warning 1, the system favours precision over automatic coverage. Auto-hide precision is about 99% for both labels, so a hidden review is very likely to be correct. Catch precision is above 91% and catch recall is 92.1% for toxic and 84.2% for spam, so most violations reach a human even when the system does not hide them automatically. At the strict 0.95 hide threshold, auto-hide recall is 54.2% for toxic and 42.4% for spam; uncertain items go to the review queue instead of being hidden. Because the calibrated probabilities are close to observed frequencies, policy thresholds can be compared directly with model scores. On the balanced model benchmark in Table 3.13, InfoXLM-base reaches a macro F1 of 0.9517, which is 0.0096 above the second model.

### 4.3.2. Estimated time saved

The product assumes 10 seconds of human effort per manually reviewed item. Under this assumption and the headline workload of 4,888 items, reviewing every item by hand would take about 13.6 hours. The system resolves 2,078 approve decisions and 1,452 hide decisions without a human, which removes 35,300 seconds, or about 9.8 hours. This is 72.2% of the manual review time. The estimate depends on the assumption and is not a measured time study; it also assumes that a moderator would otherwise read every item. The remaining review queue of 1,358 items, or 27.8% of all items, is the workload left for a human. Reducing it is a matter of policy and model tuning, as indicated by the review-rate target in Section 4.2.3.

### 4.3.3. Cost and resource use

Model inference used 1,139 MiB of GPU memory at 640.7 to 858.4 texts per second on a 4 GB laptop GPU. The CPU fallback and the single-machine deployment need no cloud service. The GPU worker sustained 66.2 events per second at the 100 requests-per-second load-test stage. Storage and infrastructure cost per 1,000 events depend on hosting prices. **[TO BE ADDED: cost per 1,000 events, based on hardware or hosting price and measured throughput, once the business-number approach is agreed.]**

## 4.4. Startup and Commercialisation Direction

**[TO BE ADDED: business model section (Lean Startup, Business Model Canvas and Design Thinking; pricing, revenue, cost and staffing) — to be written after the business-number option is chosen.]**
