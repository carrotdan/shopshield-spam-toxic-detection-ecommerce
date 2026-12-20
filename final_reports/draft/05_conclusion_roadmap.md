# Chapter 5. Conclusion and Product Roadmap

This chapter summarises what the project achieved, states what it did not achieve and sets the next steps. It uses only results reported in Chapter 3 and Chapter 4. Missing information is marked **[TO BE ADDED]**.

## 5.1. Main Results and Innovation Value

### 5.1.1. Main results

The project built a working moderation service for Vietnamese e-commerce reviews. The service receives reviews, runs a layered pipeline, hides clear violations in a reversible way, sends borderline items to a human queue and explains every decision. It runs on one machine with a database, an API process, a worker and a dashboard.

**Model and data.** A unified dataset was built from 16 public and generated sources. From 343,318 raw rows, the pipeline produced 98,706 training rows, 12,337 validation rows and 12,339 test rows. The splits are group-disjoint, with zero exact-text and zero group overlap. Of the four candidate models, **InfoXLM-base** (version 2026-12-18-infoxlm-base-v2) ranked first, with a macro F1 of 0.9517 on the balanced test set, 0.0096 above XLM-RoBERTa-base. Its probabilities were calibrated for serving, and the calibrated thresholds are 0.68 review and 0.91 hide for toxic, and 0.50 review and 0.83 hide for spam.

**Detection quality on Vietnamese real rows.** Under data warning 1, the model-only review threshold gave 92.5% precision and 91.8% recall for toxic, and 92.2% precision and 84.0% recall for spam. The precision–recall area under the curve is 0.977 for toxic and 0.966 for spam. At the system level, auto-hide precision is 99.3% for toxic and 99.4% for spam, above the 98% target. Catch recall, which includes review and hide, is 92.1% for toxic and 84.2% for spam.

**Safety and workload.** On the separate v2 safety evaluation, Vietnamese legitimate criticism recorded 0/60 false hides (0.0%; 95% Wilson CI 0.0–6.0%) and 3/60 false reviews (5.0%) under the production policy; English recorded 1/60 false hides (1.7%; 95% CI 0.3–8.9%) and 0/60 false reviews, and under the default policy both languages recorded 0/60 false hides. On the main evaluation set, the system resolved 2,078 approve decisions and 1,452 hide decisions without a person, and sent 1,358 items to the review queue. The review rate is 57.5%, above the design target of at most 15%. Under the stated assumption of 10 seconds per manual review, the system removes about 9.8 hours, or 72.2% of the manual reading time on the headline set.

**Performance.** Batched inference with dynamic padding processes 733.9 texts per second at batch size 16 and 880.8 texts per second at batch size 32, with a peak GPU memory of 1,139 MiB. The model forward pass stays within the 60 ms target at both batch sizes. With the explanation backlog limit set to 50 in the deployment configuration, the load test meets the 3,000 ms target at 20, 50 and 100 requests per second, with end-to-end 95th-percentile latencies of 1,654.7 ms, 1,948.6 ms and 1,367.0 ms. All events were accepted and processed without errors, and the worker reached 90.6 events per second at the highest offered rate. At high load, some items receive no explanation while the backlog is above that limit; decisions are unchanged.

**Engineering quality.** The moderation decision logic is a pure function tested with 18 golden cases. Tenant isolation, the role matrix, feedback transitions, preprocessing parity and the worker path have automated tests. Preprocessing uses the same cleaning function in training and serving. Every external action is a reversible hide or restore; the system never deletes or edits reviews.

### 5.1.2. Innovation value

The innovation is not a new model architecture. It is the combination of known methods into a product that fits a small Vietnamese shop:

1. **Reversible moderation for the consumer-rights law.** The system hides and restores reviews and keeps an audit trail. It never deletes content and protects harsh but legitimate low-rating reviews from automatic hiding. This turns a legal duty into a product feature.
2. **A layered pipeline with a measurable split of work.** Cheap layers run before the model, and each decision records the layer and reasons. The evaluation shows how much each layer contributes; on the current test set the rules add little because no shop rules were set.
3. **Calibrated probabilities as policy input.** Temperature scaling lowers the expected calibration error to 0.028 for toxic and 0.054 for spam, so a shop can set thresholds that match a chosen precision and workload.
4. **A Vietnamese two-label model built from mixed-quality public sources.** The dataset connects human, weak and generated labels with source caps and leakage checks. It shows how a student team can build a usable dataset without proprietary shop data.
5. **A working product with evidence.** The project delivers code, tests, a demo store, evaluation reports, a benchmark and a load test. The data warnings, remaining target gaps and explanation trade-off are reported openly.

These results support the claim that a small shop can use an automated first check and still keep a person in control of the final decision.

## 5.2. Limitations

### 5.2.1. Data and labels

The dataset comes from public sources and generated rows, not from a real shop's traffic. Its class mix is balanced, while real reviews contain many more clean items. Precision and recall from the evaluation are therefore **not production estimates**. Several sources label only one task and receive a default value in the other task, so the model can learn shortcuts from a source name. There are no rows that carry both labels. Some sources have weak or generated labels, and the spam definition differs between sources.

### 5.2.2. Evaluation

The evaluation test file and the model share the same split identifier (data warning 1). The split is group-disjoint and had no overlap, but the evaluation cannot rule out leakage on its own. An independent re-evaluation on a new test split is still pending. The offline pipeline also does not run the duplicate, burst, override and cache layers, because test rows have no author. The evaluation uses the default policy of 0.60 and 0.95, while new shops receive the calibrated thresholds of 0.68/0.91 and 0.50/0.83, so the two settings give different rates. No robust variants exist in the test split, and the 100 saved error cases have not yet been reviewed by hand. The main test export also has no category for legitimate criticism and no rating column, so the main evaluation cannot measure safety on legitimate criticism on that split. The separate safety evaluation on legitimate criticism fills this gap and reports 0/60 false hides for Vietnamese and 1/60 for English under production thresholds, but it reuses held-out test rows (no train/validation overlap) rather than a new independent split, and 60 legitimate items per language leave the 95% confidence interval upper bound above 1%, so NFR-7 is not yet statistically confirmed.

### 5.2.3. Performance and deployment

The load test ran on one laptop GPU with one worker process. With the explanation backlog limit set to 50 in the deployment configuration, the latency target was met at 20, 50 and 100 requests per second; the default limit of 200 does not meet it at 50 and 100 requests per second. Word-occlusion explanations are skipped once the queued backlog exceeds that limit, so explanation coverage is lower under high load. The model handles 733.9 to 880.8 texts per second, so the bottleneck is outside the model forward pass; profiling attributes the worker cost mainly to synchronous word-occlusion explanations. The rate limiter and login throttle live in the API process memory and do not hold across several API processes. There is no public cloud deployment, autoscaling, monitoring stack or multi-worker stress test.

### 5.2.4. Product, integration and users

WooCommerce is the only live store adapter. A manual review change in the store admin is not read back into the system. Explanations show which words influenced the score, not a causal reason. The local demo keeps the login token in browser storage and has no refresh token, single sign-on or external security test. No real user testing or pilot interview was conducted, and the time-saved figure uses a stated assumption, not a measured time study. The business model in Section 4.4 rests on assumed prices and costs, not on survey data or measured hosting costs.

## 5.3. Recommendations and Product Roadmap

### 5.3.1. Short-term actions

1. **Lower the cost of explanations.** Reduce synchronous word-occlusion work or move explanations off the critical path, so more flagged items receive explanations at 50 and 100 requests per second without breaching the latency target.
2. **Re-evaluate on an independent split.** Build a new test split from the same pipeline, train or evaluate against it, and replace the current numbers with the new ones in Chapter 4.
3. **Tune the review rate.** The review queue of 1,358 items, or 27.8% of the headline set, is the main workload left for a person. Test policy settings and recalibration to move closer to the 15% target without lowering auto-hide precision below 98%.
4. **Complete the manual review of the 100 error cases.** Record the main error themes and actions, then report them in Section 4.2.6.
5. **Collect user feedback.** Run the audit mode on one real shop's exported comments and hold short interviews with owners or moderators. Replace the placeholder in Chapter 4 and the estimated cost figures with measured data.

### 5.3.2. Medium-term roadmap

1. **Enrich the dataset.** Add rows that carry both labels and rows for robust variants such as unaccented text, leetspeak, spaced phone numbers and repeated characters. Rebalance with more clean rows and expert-checked samples.
2. **Improve the grey zone.** Add the semantic-similarity layer for near-duplicates and a local language model resolver for uncertain items. Each option stays off by default until it beats the current baseline on a held-out set.
3. **Broaden integration.** Add a Facebook adapter and read back manual store status changes. Keep the generic API channel and its signed webhook as the platform-neutral path.
4. **Measure cost.** Use the measured throughput and the hardware price to state a cost per 1,000 events and replace the assumed hosting cost in Section 4.3.3.

### 5.3.3. Long-term roadmap

1. **Production deployment.** Add a cloud deployment option, several worker processes, shared rate limiting, Prometheus metrics and alerting, and a stress test with several workers.
2. **Security hardening.** Add refresh tokens, single sign-on, and an external penetration test before a public launch.
3. **Model operations.** Add model version management in the UI, CPU export with ONNX, and a controlled process to retrain with moderator feedback while keeping the same cleaning function and parity checks.
4. **Growth.** Use pilot shops to measure adoption, review-queue load and saved time on real traffic. Price and packaging follow from these measurements, not from assumptions.

## 5.4. Closing Remarks

The project shows that a small team can build an honest moderation service for Vietnamese e-commerce reviews. It delivers a working system, a measured model and a clear set of limits. The next stage is not more features. It is better evidence: an independent evaluation, real shop feedback and a tuned policy.
