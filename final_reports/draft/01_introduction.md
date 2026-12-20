# Chapter 1. Introduction

This chapter states why the project exists, what it aims to do and for whom. It first describes the problem of spam and toxic reviews in Vietnamese e-commerce. It then defines the objectives, the contributions, the target users, the scope and the practical significance. Missing information is marked **[TO BE ADDED]**.

## 1.1. Motivation

### 1.1.1. Digital transformation and e-commerce in Vietnam

E-commerce has become a main channel for retail in Vietnam. The value of goods and services sold online reached US$32 billion in 2026, a rise of 22% against 2025 (Google, Temasek, & Bain, 2026). Section 2.1.1 gives the market indicators in Table 2.1. The number of shops with orders fell while revenue rose, so competition among shops is stronger than before.

Digital transformation also changed how buyers judge a product. Shoppers read reviews and comments from other buyers before they buy, and most say that reviews play an important role in their choice (Q&Me, n.d.). Online reviews are now part of the buying process, not an optional extra.

### 1.1.2. The practical problem for small shops

The same channel carries unwanted content: spam that moves buyers to another seller, fake or seeded reviews that push a product, and toxic comments such as insults and attacks. Section 2.1.2 gives the evidence that fake reviews affect buyer trust. No national figure exists for Vietnam, but Vietnamese news and the authorities report the problem (Vietnam Government News, 2021; VOV, 2025).

Small shops face a hard choice. Section 2.2 compares existing tools: marketplace controls, store plugins and general moderation APIs cover only part of the chain. A shop owner can read every review by hand, but that takes time and does not scale with sales. A small shop has no moderation team.

The problem has a legal side as well. The Law on Protection of Consumer Rights No. 19/2023/QH15 forbids blocking the display of consumer reviews, except when a review violates the law or social ethics (Socialist Republic of Vietnam, 2023). A shop must therefore not hide a harsh but honest complaint. Any hide action must be fair, recorded and reversible. This rule shapes the product: the system hides and restores reviews, and it never deletes them.

### 1.1.3. Technology trends

Section 2.1.3 and Section 2.4 describe the technology trends in detail. Pretrained multilingual Transformer models can be fine-tuned for Vietnamese text classification (Devlin et al., 2019; Conneau et al., 2020). A base-size model can run on a laptop GPU, so a small team does not need cloud infrastructure. Hosted language models need no training, but they cost money per call, send data outside the system and offer less control over labels. A local model with a clear policy is therefore a better base for a shop that cares about cost and privacy.

## 1.2. Objectives and Contributions

### 1.2.1. General objective

The general objective is to design, build and evaluate a multi-tenant moderation service for Vietnamese e-commerce reviews. The service detects spam and toxic content, hides clearly violating reviews in a reversible way, sends borderline items to a human queue, and explains every decision. It must be deployable by a small shop and must have a realistic path to commercial use.

### 1.2.2. Specific objectives

The project has five specific objectives. Table 1.1 lists them with the chapter that reports each one.

*Table 1.1. Specific objectives and where they are reported.*

| ID | Objective | Report location |
|---|---|---|
| O1 | Analyse the problem, the market and the needs of Vietnamese shops | Chapter 1 and Chapter 2 |
| O2 | Design the system, the database, the moderation pipeline and the dashboard | Chapter 3 |
| O3 | Build a working MVP with a trained model, a worker, a store integration and a dashboard | Chapter 3 |
| O4 | Evaluate detection quality, latency, throughput and the contribution of each layer | Chapter 4 |
| O5 | Propose a business model and a commercialisation direction | Chapter 4 and Chapter 5 |

The objectives follow the order of the work. The analysis defines the requirements. The design turns the requirements into components. The MVP shows that the components work together. The evaluation measures whether the result is effective and safe. The business proposal shows how the result can reach a customer.

### 1.2.3. Main contributions

The project makes five contributions:

1. **A layered moderation pipeline.** Cheap checks run first: empty text, moderator overrides, cached exact texts, tenant rules, duplicate and burst checks. The machine learning model runs next, and a human queue handles uncertain items. Each decision records the layer and the reasons.
2. **A Vietnamese multi-label model.** A Transformer model classifies toxic and spam as independent labels. It is fine-tuned on a unified dataset built from 16 public and generated sources. Probabilities are calibrated so that policy thresholds can be applied directly.
3. **Safe external actions.** The system only hides and restores reviews through the store API. It never deletes or edits content. A low-rating guard protects harsh but legitimate negative reviews from automatic hiding. Every hide decision has a stored reason and appears in the audit trail.
4. **A measurable evaluation.** The evaluation reports model-only and system-level results, calibration, the contribution of each layer, error cases, inference throughput and a load test on the local deployment. It states its data warnings openly.
5. **A working product for a small shop.** The MVP delivers the full moderation flow on one machine for a small shop, with multi-tenant access and a web dashboard.

These contributions share one goal: detection quality that a shop owner can check and trust. The project prefers a small set of measured results to a long list of features.

## 1.3. Target Users and Scope

### 1.3.1. Target users

The product serves small and medium shops that sell online, mainly on WooCommerce stores and on independent platforms with an API. Table 1.2 lists the roles inside a shop and what each role can do.

*Table 1.2. User roles and main permissions.*

| Role | Who | Main permissions |
|---|---|---|
| Owner | Shop owner or manager | Full control of the shop account: policy, rules, channels, API keys, users, queue and audit |
| Moderator | Shop staff | Review queue actions, decision log and playground; cannot change policy, rules, channels or users |
| Administrator | Platform operator | Creates shop accounts and owners; sees system and model status and aggregate statistics; cannot read shop review text |

The roles follow a simple rule. A moderator decides on single items. An owner sets the rules. The platform operator keeps the service running but does not read shop data. A buyer is not a user of the product. The buyer only sees the store, where hidden reviews disappear and restored reviews return.

### 1.3.2. Technology and functional scope

The project covers the following scope:

- **Content type:** text reviews and comments in Vietnamese and English, with a focus on Vietnamese.
- **Labels:** two independent labels, toxic and spam.
- **Timing:** asynchronous and post-publish. The store publishes the review first, and the service processes it afterwards. There is no approve-before-publish queue.
- **Decisions:** approve, review and hide. Only a hide decision acts on the store, and the action is reversible.
- **Store channels:** a WooCommerce store through its public REST API with polling, a generic API channel with an outbound webhook, and a simulator for tests and demonstrations.
- **System parts:** an API process, a worker that loads the model, a PostgreSQL database used as both the store and the queue, and a web dashboard.
- **Operating modes:** active mode, shadow mode that logs decisions without acting, and review-only mode that turns hide into review.
- **Policy:** thresholds, mode and feature switches stored per shop, not in code.
- **Privacy and audit:** hashed author identifiers, text retention with a default of 90 days, and an audit trail for policy changes and moderator actions.

The scope follows the decision to keep the product small enough for a solo project. Each part must be measurable or testable, or it does not enter the MVP.

### 1.3.3. System limits and non-goals

The project does not include these items:

- Payments, orders, a custom storefront or a mobile application.
- A queue that blocks reviews before they are published.
- Single sign-on or third-party login.
- Email notifications.
- Automatic retraining and automatic deployment of new models.
- Direct Shopee or TikTok Shop adapters.
- An external large language model API in the default configuration.

The project also has limits that come from the data. There is no real user testing yet. The evaluation uses the test split of the same dataset build as the model, so the numbers are not production estimates and an independent re-evaluation is future work. With the explanation backlog limit used in deployment, the load test met the latency target at all three tested request rates. These limits are stated in Chapter 4 and Chapter 5.

### 1.3.4. Deployment environment

The system runs on one machine with Docker Compose. The stack contains PostgreSQL, the API process, a worker with an optional GPU configuration, and a web service for the dashboard. The demonstration store is a separate stack with WordPress and WooCommerce. The GPU used for the model is a laptop GPU with 4 GB of memory. The system is not deployed to a public cloud, and it does not need a paid external service.

## 1.4. Practical Significance

### 1.4.1. Solving a real problem

Shop owners already spend time reading reviews. Manual handling works for a small number of reviews, but it slows down as sales grow. The project automates the clear cases and sends unclear cases to a person. The evaluation in Chapter 4 shows how many items need no human action and how many leave the review queue. The estimate uses a stated assumption of 10 seconds of human effort per review; it is not a measured time study.

### 1.4.2. Deployability

The product is designed for a machine that a small shop or a student team already has. It runs without cloud services, and the model takes 1,139 MiB of GPU memory during inference. A shop can start in shadow mode, compare the system decisions with its own actions, and switch to active mode later. Policy thresholds are adjustable per shop, so a shop does not need a new model to change its strictness. Shadow mode, review-only mode and the audit export make the first contact low risk.

### 1.4.3. Startup scalability

Several product choices support commercial use. The service is multi-tenant from the first version, so one deployment can serve several shops with separate data, policies and rules. Each shop pays only for the workload it sends, and the model can run locally without per-call fees. The reversible hide and restore action fits the consumer-rights law, which lowers a barrier to adoption. The layered design also leaves room for new layers, such as a semantic check or a local language model for uncertain items, without changing the rest of the system. No revenue, price or customer count is claimed here; Chapter 4 shows the business direction and states which numbers are assumptions.

### 1.4.4. Report structure

The rest of the report follows the five objectives. Chapter 2 gives the market, competitor and theory background. Chapter 3 presents the design, the data and training pipeline, and the MVP. Chapter 4 reports the deployment, the evaluation results and the business direction. Chapter 5 gives the conclusion, the limitations and the product roadmap.
