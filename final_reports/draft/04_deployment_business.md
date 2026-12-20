# Chapter 4. Deployment and Business Models

This chapter shows the system running on a real deployment, reports how well it detects violations, and sets out the business direction that follows from the results. All numbers refer to the final model, InfoXLM-base version 2026-12-18-infoxlm-base-v2. Screen captures and the optional real-shop case study are marked **[TO BE ADDED]**.

## 4.1. Deployment Results

The system was deployed on the single machine described in Section 3.1.5, and the deployment was checked on 18 December 2026. The check covers the running services and one moderation cycle on the demo store.

### 4.1.1. Deployment setup

The application stack runs in Docker Compose with four services: PostgreSQL 16, the FastAPI application, a GPU worker for the model and a web service for the dashboard. The WooCommerce demo store runs in a second stack with MariaDB 11, WordPress with PHP 8.2 and WooCommerce. To give the worker access to the GPU, the host needs the NVIDIA Container Toolkit, version 1.20.3 in this deployment, and Docker must be restarted after the toolkit is installed.

The check on 18 December 2026 found the deployment healthy. The health endpoint answered and the database was reachable. Inside the worker container, PyTorch 2.15.0 on CUDA 13.2 detected an NVIDIA GeForce RTX 3050 Ti Laptop GPU with 4 GB of memory and loaded model version 2026-12-18-infoxlm-base-v2. The worker runs alone, so the model is loaded once. The system status endpoint reported status *ok* and showed the calibrated thresholds that new tenants receive: toxic 0.68 for review and 0.91 for hide, spam 0.50 for review and 0.83 for hide. The benchmark and load tests later in this chapter ran on the same GPU, on Linux x86-64 with Python 3.12.3.

### 4.1.2. Demo and usage case study

The demo store lets the team watch the pipeline on a real WooCommerce site. One moderation cycle starts when the seed script loads normal reviews, spam with phone numbers or links, and toxic comments into the demo store. The worker polls the store, runs each review through the pipeline and stores one decision per review. On the storefront, reviews with a hide decision disappear while normal reviews stay visible. On the dashboard, the hidden-review list shows each hidden item, and the detail drawer shows its scores, reasons and influential words. A harsh but legitimate low-rating review receives a review decision and waits in the human queue. When a moderator restores a hidden review, the worker sends a restore action to the store and the change is written to the audit log. The policy screen can preview a threshold change before it is saved, and the audit screen can export the decision history as a CSV file. Table 4.1 lists the main cases and the response that each one should produce.

*Table 4.1. Usage cases on the demo store.*

| Case | System response |
|---|---|
| Review with a phone number and a link | Rules supply the contact evidence, the model scores the text, the review is hidden |
| Harsh but legitimate complaint | Sent to the review queue for a moderator |
| Hidden review restored by a moderator | Visible on the store again; change recorded in the audit log |
| Policy threshold change | Preview shows the expected effect before saving |

**[TO BE ADDED: end-to-end demo evidence (screen captures of the storefront before and after hiding a review, the Review queue, the detail drawer, the Overview screen, the Playground and the Audit screen).]**
**[TO BE ADDED: real-shop case study in audit mode (a shop's exported comments, counts and time-saved estimate); optional, the demo store can be used if no real data is available.]**

## 4.2. Testing and Evaluation

The evaluation answers four questions: how well the pipeline detects violations, whether it hides legitimate criticism, how fast the model runs, and how the system behaves under load. The automated tests, the code audit and the state of user feedback complete the picture.

### 4.2.1. Evaluation data and setup

The offline evaluation ran on 18 December 2026 on the balanced test export of 12,339 reviews, with the deployed InfoXLM-base model in active mode. The test set is about one third clean, one third toxic-only and one third spam-only, which differs from a real shop, and English and synthetic rows inflate the all-language rates; the all-language review rate of 66.9% and spam auto-hide precision of 99.7% appear only for reference. The headline numbers therefore use only Vietnamese rows with human or weak labels: 4,888 items, without synthetic or foreign rows.

The pipeline processed every row through normalisation, the rules layer with an empty tenant rule set, the model and the decision function, under the default policy of 0.60 for review and 0.95 for hide on both labels. The duplicate and burst layer did not run, because test rows have no author information. These thresholds differ from the calibrated thresholds that new tenants receive (Section 4.1.1), so the rates below describe the default policy, not the production setting.

> **Data warning 1 — split identifier.** The test file and the model carry the same split identifier, v2-unified-balanced-seed42. The leakage guard of the evaluation script stopped the first run, and the report was produced with an explicit override flag that prints a warning in the report header. The test split is the group-disjoint held-out split of the same dataset build, with zero exact-text and zero group overlap with the training and validation sets. However, because the identifier is shared, the harness cannot rule out possible leakage. An independent re-evaluation on a new split is future work. These numbers are therefore **not** production estimates.

For this reason, the rates in this chapter are read as a comparison between configurations, not as expected rates on live traffic.

### 4.2.2. Safety on legitimate criticism

The test export has no category for legitimate criticism and no rating column, so the main evaluation cannot measure false hides on harsh but honest complaints. A separate offline evaluation on 19 December 2026 filled this gap with a 300-row labelled set that contains 60 legitimate criticism items per language. The set reuses held-out rows of the same dataset build with zero overlap with training or validation; it does not add an independent split.

Under the production thresholds of Section 4.1.1, Vietnamese recorded 0/60 false hides (0.0%; 95% Wilson interval 0.0–6.0%) and 3/60 false reviews (5.0%). English recorded 1/60 false hides (1.7%; 95% interval 0.3–8.9%) and 0/60 false reviews. Under the default policy of 0.60/0.95, both languages recorded 0/60 false hides and 2/60 false reviews (3.3%). The point estimates are therefore below the 1% false-hide target, but 60 items per language are too few to confirm it at 95% confidence, because the interval for Vietnamese reaches 6.0%.

### 4.2.3. Model-only quality

Model-only evaluation isolates the classifier from the rules and the decision function. Table 4.2 shows the model-only quality on the 4,888 Vietnamese real rows under the default thresholds. Positives are 2,082 toxic reviews out of 3,027 rows with a known toxic label, and 736 spam reviews out of 1,107 rows with a known spam label.

*Table 4.2. Model-only metrics on Vietnamese real rows.*

| Label | Threshold | True positives | False positives | False negatives | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|
| Toxic | Review | 1,912 | 154 | 170 | 92.5% | 91.8% |
| Toxic | Hide | 1,128 | 7 | 954 | 99.4% | 54.2% |
| Spam | Review | 618 | 52 | 118 | 92.2% | 84.0% |
| Spam | Hide | 307 | 1 | 429 | 99.7% | 41.7% |

The two thresholds work as a trade-off. The review threshold finds most positives; the hide threshold raises precision to 99.4% for toxic and 99.7% for spam but lowers recall to 54.2% and 41.7%, because uncertain items stay below the hide threshold. The precision–recall area under the curve is 0.977 for toxic and 0.966 for spam. The expected calibration error is 0.028 for toxic and 0.054 for spam, so predicted probabilities are close to observed frequencies and can be compared directly with policy thresholds. InfoXLM-base was selected from the four candidates in Section 3.6.5; Table 3.13 and Figures 3.15 and 3.16 report that comparison.

Figure 4.1 shows the model-only confusion matrices at the review threshold, a count of correct and wrong predictions for each true class. Panel (a) uses the 3,027 toxic rows with a known label; panel (b) uses the 1,107 spam rows with a known label.

![Figure 4.1. Model-only confusion matrices of InfoXLM-base at the review threshold on the Vietnamese real rows: (a) toxic; (b) spam](figures/fig4_1_confusion_matrices.png)

*Figure 4.1. Model-only confusion matrices of InfoXLM-base at the review threshold on the Vietnamese real rows: (a) toxic; (b) spam.*

Both matrices have more false negatives than false positives, which matches the lower recall than precision in Table 4.2. They also show 791 true negatives for toxic and 319 for spam, which are not in the table.

### 4.2.4. System-level decisions and workload

At system level, the full pipeline counts a hide decision as a positive prediction. The catch measure also counts review decisions, because a review decision sends the item to a human instead of letting it pass unseen. Normal pass-through, the share of clean items approved automatically, is 81.1% for toxic and 86.0% for spam. Table 4.3 shows the results.

*Table 4.3. System-level decisions on Vietnamese real rows.*

| Label | Measure | True positives | False positives | False negatives | Precision | Recall |
|---|---|---:|---:|---:|---:|---:|
| Toxic | Auto-hide | 1,128 | 8 | 954 | 99.3% | 54.2% |
| Toxic | Catch (hide and review) | 1,918 | 179 | 164 | 91.5% | 92.1% |
| Spam | Auto-hide | 312 | 2 | 424 | 99.4% | 42.4% |
| Spam | Catch (hide and review) | 620 | 52 | 116 | 92.3% | 84.2% |

Auto-hide precision is 99.3% for toxic and 99.4% for spam, above the 98% design target under data warning 1. The catch rows show the cost of that conservative hide threshold: 92.1% of toxic items and 84.2% of spam items are flagged by a hide or review decision.

On the 4,888 items the pipeline made 2,078 approve decisions (42.5%), 1,358 review decisions (27.8%) and 1,452 hide decisions (29.7%). The review rate, review plus hide, is 57.5%, above the design target of at most 15%. Layer attribution shows that only 14 items (0.3%) were resolved before the model, by the empty-text check, and 4,874 reached the model. Most items reach the model because the test set has no tenant rules, no overrides, no duplicates or bursts, and very little empty text.

### 4.2.5. Contribution of the pipeline layers

To see how much the rules layer adds, the evaluation also ran the pipeline with rules only and with model only. Table 4.4 compares the three setups.

*Table 4.4. Contribution of the pipeline layers on Vietnamese real rows.*

| Setup | Spam auto-hide precision | Spam auto-hide recall | Spam catch recall | Toxic auto-hide precision | Toxic catch recall |
|---|---:|---:|---:|---:|---:|
| Rules only | 0.0% | 0.0% | 3.5% | 0.0% | 0.1% |
| Model only | 99.7% | 41.9% | 84.0% | 99.3% | 92.1% |
| Rules and model (full pipeline) | 99.4% | 42.4% | 84.2% | 99.3% | 92.1% |

Rules alone catch little because the tenant rule set is empty, so only the built-in contact checks can fire. The model-only and full pipelines are close. Contact evidence raises spam catch recall by 0.2 percentage points, from 84.0% to 84.2%, and lowers spam auto-hide precision by 0.3 points, from 99.7% to 99.4%, while toxic catch recall stays at 92.1%. On this test set, tenant-specific rules have no effect; the small differences come from the built-in contact checks.

### 4.2.6. Error analysis

The evaluation saved 100 error cases for manual review: 30 toxic false negatives, 28 toxic false positives, 30 spam false negatives and 12 spam false positives. Three patterns stand out.

1. **Most false negatives sit just below the hide threshold.** All 30 toxic and all 30 spam false negatives have a score between 0.939 and 0.950 and receive a review decision, so the system sends them to a human queue.
2. **Toxic false positives come mostly from general comment text.** 20 of the 28 are English, and 20 are from the general Jigsaw comment corpus, which contains political and insulting speech outside e-commerce. Two of the 28 have a low toxic score and are hidden by the spam label instead.
3. **Spam errors cluster on the boundary between detailed praise and promotion.** 21 of the 30 spam false negatives come from the Vietnamese spam review source and contain repeated characters, emoji or praise that the source labels as spam. 9 of the 12 spam false positives are English detailed product reviews from a fake-review dataset.

**[TO BE ADDED: manual label check of these cases — confirm the true label of each case and list the actions taken.]**

Figure 4.2 shows the decision workload from Section 4.2.4 and the 100 saved error cases. Panel (a) plots the three decision counts; panel (b) groups the error cases by label and type.

![Figure 4.2. Decision workload and saved error cases on the Vietnamese real rows: (a) decision counts; (b) error cases by label and type](figures/fig4_2_workload_errors.png)

*Figure 4.2. Decision workload and saved error cases on the Vietnamese real rows: (a) decision counts; (b) error cases by label and type.*

Panel (b) shows that missed positives outnumber false alarms for both labels, which matches the higher precision than recall in Table 4.3.

### 4.2.7. Model inference benchmark

Inference speed was measured on 19 December 2026 with 512 texts, batching in groups of 16 and 32 texts, and a peak GPU memory of 1,139 MiB. Batching with dynamic padding is compared with processing texts one by one; dynamic padding cuts each batch to the length of its longest text, so short texts waste less computation. Table 4.5 shows the results.

*Table 4.5. Inference benchmark of InfoXLM-base on the RTX 3050 Ti Laptop GPU.*

| Batch size | Mode | Texts per second | Tokens per second | Median latency (ms) | 95th percentile (ms) | 99th percentile (ms) |
|---:|---|---:|---:|---:|---:|---:|
| 16 | Dynamic padding | 733.9 | 12,437.9 | 17.9 | 29.4 | 104.6 |
| 16 | One by one | 106.5 | 1,804.8 | 148.8 | 154.8 | 160.2 |
| 32 | Dynamic padding | 880.8 | 14,926.6 | 33.0 | 51.9 | 62.1 |
| 32 | One by one | 107.6 | 1,824.3 | 294.6 | 307.3 | 310.5 |

Dynamic padding with batching gives 6.9 times the throughput of one-by-one calls at batch size 16 and 8.2 times at batch size 32. The design target for the model forward pass is a 95th-percentile latency of at most 60 ms per batch for a typical review of about 60 tokens. The target is met at both batch sizes, with 29.4 ms at batch size 16 and 51.9 ms at batch size 32. Figure 4.3(a) compares the throughput values with the one-by-one calls, which supports batched inference in the worker.

### 4.2.8. Load test

The load test on 19 December 2026 sent events from the test set to the local API with the final model on the GPU worker, using the offered rates 20, 50 and 100 requests per second for 15 seconds each. All 300, 750 and 1,500 sent events were accepted and processed. During the test the worker skipped word-occlusion explanations once the queued backlog passed a limit of 50; the default limit is 200. Word-occlusion explanations are advisory and do not change decisions, so the worker kept decision latency bounded under high load. Table 4.6 shows the results, and Figure 4.3(b) plots the end-to-end 95th-percentile latency against the 3,000 ms target.

*Table 4.6. Load test results with the final model on the GPU worker.*

| Offered rate (requests/s) | Processed | HTTP 429 | Errors | Maximum backlog | Sustained throughput (events/s) | Ingestion 95th percentile (ms) | End-to-end 95th percentile (ms) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 20 | 300 | 0 | 0 | 35 | 18.8 | 14.8 | 1,654.7 |
| 50 | 750 | 0 | 0 | 106 | 45.4 | 13.9 | 1,948.6 |
| 100 | 1,500 | 0 | 0 | 150 | 90.6 | 16.2 | 1,367.0 |

Sustained throughput rises with the offered rate, and the end-to-end 95th-percentile latency stays below the 3,000 ms target at all three rates. The system accepted every event without a rate-limit response or an error.

> **Data warning 2 — latency target under the explanation backlog limit.** The target is met at all three offered rates with the explanation backlog limit set to 50. With the default limit of 200, the target is not met at 50 and 100 requests per second. The worker stays slower than the offered rate during the send window, so the backlog grows and drains after sending stops. Profiling showed that synchronous word-occlusion explanations dominate worker time, while the model alone handles 733.9 to 880.8 texts per second. The trade-off is that some flagged items receive no stored explanation at high load; decisions and detection metrics are unchanged.

Figure 4.3 combines the inference benchmark with the load-test latency against their targets. Panel (a) uses the throughput values from Table 4.5; panel (b) uses the end-to-end 95th-percentile latency from Table 4.6.

![Figure 4.3. Model inference throughput and load-test latency against targets: (a) throughput by batch size; (b) end-to-end p95 latency by offered rate](figures/fig4_3_benchmark_loadtest.png)

*Figure 4.3. Model inference throughput and load-test latency against targets: (a) throughput by batch size; (b) end-to-end p95 latency by offered rate.*

The two panels show that the model forward pass is not the bottleneck: the backlog limit of 50, which keeps word-occlusion explanations off the critical path, is what holds the higher rates within the latency target.

### 4.2.9. Automated tests and code audit

The automated backend test suite contains 133 test functions in 23 files. It covers 18 golden decision cases, normalisation, tenant isolation, the role matrix, feedback transitions, pipeline and worker behaviour, channel adapters with mocked external HTTP, audit mode, near-duplicate lookup and policy preview. A separate code audit of the backend, frontend and specifications found 13 issues; 12 were fixed or corrected in code or documentation, and one behaviour was kept as designed, namely the tab that lists confirmed hidden reviews so that a moderator can find and restore them. The remaining findings were smaller corrections to logging and request identifiers, queue ordering, export paging, input bounds, threshold fallback, rule evaluation order and layer labels. The suite and the audit give regression coverage for the pipeline and for tenant isolation, but they do not replace user testing, which is reported next.

### 4.2.10. User feedback

No real user testing was conducted, so there is no user feedback to report. The planned pilot invites 20 to 30 students to use the dashboard and demo store for one week, then asks a five-point survey on ease of use, satisfaction with hidden items, false blocks they noticed, clarity of the reasons and the restore flow. The pilot will also read appeal and restore counts from the system to estimate the real false-hide rate. **[TO BE ADDED: pilot results, once collected.]**

## 4.3. Effectiveness Analysis

The results above answer three practical questions: whether the accuracy is good enough to trust, how much moderation time the system saves, and what resources it needs to run.

### 4.3.1. Accuracy gain

Under data warning 1, the system favours precision over automatic coverage. Auto-hide precision is above 99% for both labels (Table 4.2 and Table 4.3), so a hidden review is very likely to be correct. Catch precision is above 91% and catch recall is 92.1% for toxic and 84.2% for spam, so most violations reach a human even when the system does not hide them. Calibration lets thresholds be compared directly with model scores, so a tenant can change the trade-off without retraining. On the balanced model comparison in Table 3.13, InfoXLM-base reaches a macro F1 of 0.9517, 0.0096 above the second model. That comparison rests on one run per model with one seed, so the gap does not support a firm conclusion; three to five runs per model or a bootstrap interval on the test set would be needed.

### 4.3.2. Estimated time saved

The product assumes 10 seconds of human effort per manually reviewed item. With 4,888 items, reviewing every item by hand would take about 13.6 hours. The system resolves 2,078 approve decisions and 1,452 hide decisions without a human, which removes 35,300 seconds, or about 9.8 hours, so 72.2% of the manual review time is saved. This estimate depends on the assumption and is not a measured time study; it also assumes that a moderator would otherwise read every item. The remaining review queue of 1,358 items, or 27.8%, is the workload left for a human. Table 4.7 compares manual moderation with the system.

*Table 4.7. Manual moderation compared with ShopShield AI.*

| Criterion | Manual moderation | ShopShield AI |
|---|---|---|
| When an item is handled | When a moderator next opens the store | Shortly after publish, as the worker polls the store |
| Items a person must read | All items | Review and hidden items; approved items need no reading |
| Consistency | Depends on the moderator | One model, one rule set and one policy for every item |
| Explanation and trace | Manual edits, weak trace | Scores, reasons, influential words and an audit log |

The saving holds only while the review rate stays low. On the balanced test set the queue still holds 27.8% of items, and no user study has measured how much time a moderator actually saves.

### 4.3.3. Cost and resource use

Model inference used 1,139 MiB of GPU memory and processed 733.9 to 880.8 texts per second on a 4 GB laptop GPU. The CPU fallback and the single-machine deployment need no cloud service. At the 100 requests-per-second load-test stage the worker sustained 90.6 events per second, about 326,000 events per hour on one worker, so the hosting cost per event equals the hourly hosting cost divided by about 326,000. For comparison, public list prices for general moderation are US$0.38 per 1,000 text records for Azure AI Content Safety (Azure, n.d.) and US$0.50 per 1,000 text requests for Hive (Hive, n.d.). **[TO BE ADDED: hosting cost per 1,000 events, from the chosen hosting price and the measured throughput.]**

## 4.4. Startup and Commercialisation Direction

The startup direction follows from a simple observation: a small shop needs Vietnamese spam and toxic detection without a moderation team or a cloud budget. This section works through the Lean Startup hypotheses and a Business Model Canvas. Every price and cost here is an assumption for illustration, not a survey result or a measured figure.

### 4.4.1. Problem and Lean Startup hypotheses

Small Vietnamese stores receive spam and toxic reviews and have only manual moderation or plugins that target spam alone (Table 2.5). Table 4.8 lists the hypotheses that the pilot in Section 4.2.10 can test.

*Table 4.8. Hypotheses to test in the pilot stage.*

| Hypothesis | How it is tested | Success signal |
|---|---|---|
| Stores face spam and toxic reviews often enough to pay | Interviews and review exports from 5 to 10 stores | Most stores report a repeated problem |
| Hidden reviews are correct at least 99% of the time | False-hide rate and appeal counts | False-hide rate at or below 1% with a tight interval |
| The review flow fits a store's workflow | WooCommerce pilot for one week | Store keeps the adapter active |
| A paid plan fits a small store budget | Price test with pilot stores | Several stores accept a paid plan |

None of the four hypotheses has been tested yet, because no user testing was conducted.

### 4.4.2. Business Model Canvas

Table 4.9 summarises the proposed business model in the nine Canvas blocks.

*Table 4.9. Business Model Canvas for ShopShield AI.*

| Block | Content |
|---|---|
| Customer segments | Small and medium Vietnamese online stores on WooCommerce or a custom platform |
| Value proposition | Vietnamese spam and toxic detection; reversible hide and restore; review queue; per-tenant policy and audit trail |
| Channels | Product website, API documentation, WooCommerce plugin, seller and developer communities |
| Customer relationships | Free trial, email or chat support, periodic moderation report |
| Revenue streams | Monthly subscription by volume; self-hosted licence; custom tuning with store data |
| Key resources | Fine-tuned InfoXLM-base model, Vietnamese review datasets, backend and dashboard code, small team |
| Key activities | Operate the API and worker, refresh data and model, support integrations |
| Key partners | Cloud or GPU providers, Vietnamese NLP dataset holders, plugin ecosystem |
| Cost structure | Inference server or GPU, database, retraining, data labelling, staff |

The Canvas describes a self-hostable product with a low fixed cost, because the model runs on one modest GPU and the demo needs no cloud service.

### 4.4.3. Pricing, cost and market entry

Public prices of related tools set the range. Anti-spam plugins cost about US$12 per year for CleanTalk (CleanTalk, n.d.) or US$9.95 per month for Akismet Pro (Akismet, n.d.). Review platforms such as Yotpo start at US$89 per month (Yotpo, 2026), general moderation APIs charge US$0.38 to US$0.50 per 1,000 text records (Section 4.3.3), and Vietnamese social listening starts at VND 14,000,000 per month (YouNet Media, 2024). The lower-priced plugins filter spam only and do not judge toxic language (Table 2.5); ShopShield adds Vietnamese toxic detection, a review queue and reversible store actions. Table 4.10 gives an illustrative package structure; the prices are assumptions.

*Table 4.10. Illustrative service packages for ShopShield AI.*

| Package | Target | Monthly limit | Price (assumed) |
|---|---|---|---|
| Free | Personal store, trial | 1,000 reviews | VND 0 |
| Basic | Small store | 20,000 reviews | VND 199,000 per month |
| Professional | Medium store | 200,000 reviews, policy preview and audit export | VND 990,000 per month |
| Self-hosted | Organisation with data control needs | No limit, own hardware | Per contract |

The main recurring costs are hosting, retraining and support. One worker on a mid-range GPU handles about 326,000 events per hour (Section 4.3.3), and training can use a shared or free GPU tier. Market entry has four stages:

1. **Internal trial.** Measure the real false-hide rate and settle the open items from the evaluation.
2. **Pilot.** Run three to five small stores on the WooCommerce adapter and test the survey and price questions in Table 4.8.
3. **Paid launch.** Offer the packages in Table 4.10.
4. **Expansion.** Add more platforms and content types once the pilot confirms the workflow.
