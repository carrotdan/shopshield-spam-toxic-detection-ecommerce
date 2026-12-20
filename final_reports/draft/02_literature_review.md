# Chapter 2. Literature Review and Background

This chapter gives the background that the rest of the report depends on. It first describes the Vietnamese e-commerce market and the problem of spam and toxic reviews. It then compares related products and analyses the market with PESTEL, Porter's Five Forces and SWOT. From that analysis it derives the system requirements. The last section explains the theory behind the models, techniques and metrics used in Chapter 3 and Chapter 4. Missing information is marked **[TO BE ADDED]**.

## 2.1. Overview of the Field

### 2.1.1. E-commerce and online reviews in Vietnam

Vietnam has a large and fast-growing e-commerce market. Table 2.1 shows the main indicators used in this report (Google, Temasek, & Bain, 2026; Metric, 2026; DataReportal, 2026). The sources use different definitions, so their numbers are not added together.

*Table 2.1. Main indicators of the Vietnamese e-commerce market.*

| Indicator | Value | Source and definition |
|---|---|---|
| E-commerce GMV in 2026 | US$32 billion, +22% year on year | e-Conomy SEA 2026; goods and services sold online |
| E-commerce GMV in 2030 (forecast) | US$61 billion | e-Conomy SEA 2026 |
| GMV on Shopee, TikTok Shop, Lazada and Tiki in 2025 | VND 429.7 trillion, +34.75% against 2024 | Metric 2025; four major marketplaces only |
| Shops with orders on the four marketplaces in 2025 | 601,780 shops, −7.43% against 2024 | Metric 2025 |
| Internet users in Vietnam | 85.6 million, 84.2% of the population | DataReportal, October 2025 |

The market is large, and most of the population is online. Metric reports fewer shops with orders but higher revenue per shop in 2025. This suggests that competition among shops is increasing.

Online reviews strongly influence purchase decisions. In a survey of 200 shoppers in Hanoi and Ho Chi Minh City, 78% said that reviews play an important role in their choice (Q&Me, n.d.). The same survey reported that 69% trust reviews with photos or video and that 74% need at least 50 reviews before they trust a product. The sample is small and covers only two cities, so the percentages describe the survey group, not all shoppers in Vietnam.

### 2.1.2. Fake reviews, spam and toxic content

Fake reviews, spam and toxic comments damage trust in a shop. Table 2.2 lists the evidence used in this report, with one source per row. No reliable national estimate exists for the share of Vietnamese reviews that are fake, spam or toxic. The report states this gap openly.

*Table 2.2. Evidence on fake reviews, spam and harmful content.*

| Finding | Value or scope | Source and limits |
|---|---|---|
| Share of fake reviews on nine UK platforms | 11–15% in three product categories, from 2.1 million reviews analysed | UK Department for Business and Trade, 2023; UK only |
| Effect of subtle fake reviews on choice | Shoppers were 3.1% more likely to buy a product with subtle fake reviews | Experiment with 4,900 UK shoppers; stated choice, not real purchases |
| Reviews and trust in Europe | 78% say reviews matter; 75% say fake reviews hurt trust | Euroconsumers, 2025; 4,200 adults in four countries |
| Fake reviews blocked by Amazon | More than 250 million in 2023 and more than 275 million in 2024 | Company-reported enforcement counts, not a prevalence rate |
| Websites with unconfirmed authentic reviews | 144 of 223 websites checked | European Commission, 2022; screening, not a fake-review rate |
| Shopee accounts linked to fake orders or reviews | About 23,000 accounts handled in September 2025 | VOV, 2025; company-reported count |
| Fake reviews in Vietnam | Reported as a problem on platforms, blogs and social networks | Vietnam Government News, 2021; no national prevalence rate |

The evidence shows that fake reviews are common enough to affect buyer choice. UK research puts their share in the low tens of percent in some categories. Vietnamese media report a similar problem, but no national rate is published. Shop owners also handle toxic comments, such as insults and offensive language. The project therefore addresses two labels: **toxic** and **spam**. This definition comes from the product design, not from a public benchmark. Vietnamese research datasets exist for hate speech comments (Luu et al., 2021) and for e-commerce spam reviews (Van Dinh et al., 2022), but neither covers both labels together.

### 2.1.3. Trends in content moderation technology

Content moderation methods have developed in stages. Table 2.3 summarises the main families and how each one works.

*Table 2.3. Families of content moderation methods.*

| Family | How it works | Strengths | Limits |
|---|---|---|---|
| Rule-based filters | Match keywords, phone numbers, URLs and regular expressions | Fast, cheap, easy to explain | Easily evaded; no context; high false alarms on legitimate text |
| Classical machine learning | Train a classifier on hand-crafted features such as word counts | Lightweight; needs few resources | Needs feature engineering; weak on free text and context |
| Deep learning with Transformers | Fine-tune a pretrained encoder such as BERT on labelled examples | Learns context, slang and language patterns | Needs labelled data, a GPU and more inference time |
| Large language model APIs | Call an external model and map its output to policy categories | Broad language coverage; no training | Per-request cost, data leaves the system, latency, less control over labels |
| Layered moderation | Run cheap checks first, then the model, then human review | Fast on simple cases; keeps the model for unclear cases | Complex to configure and test |

Three trends follow from this table. First, moderation systems combine rules with machine learning, because neither layer is enough alone (Wulczyn et al., 2017). Second, small shops cannot afford enterprise moderation teams, so tools move toward automated decisions with a human queue for uncertain items. Third, regulators ask platforms to explain and reverse moderation decisions. This pushes design toward reversible actions and audit trails. The layered design used in this project follows these three trends.

## 2.2. Market and Competitor Analysis

This section compares the products and services that a Vietnamese shop can use today. It groups them into four families: general moderation APIs, review plugins for online stores, marketplace tools and social listening platforms. The comparison uses public product pages and price lists accessed on 17 December 2026. Prices may change.

### 2.2.1. General content-moderation APIs

Table 2.4 compares the main general moderation services (Google Jigsaw, n.d.; OpenAI, n.d.; Azure, n.d.; Hive, n.d.; Bodyguard.ai, n.d.; Besedo, n.d.; CleanSpeak, n.d.). Most of them return scores or categories through an API. They do not manage a shop's review queue or hide reviews on a store.

*Table 2.4. General content-moderation APIs.*

| Service | Main function | Vietnamese support | Store integration and actions | Public price |
|---|---|---|---|---|
| Google Perspective API (Jigsaw) | Scores comments for toxicity and related attributes | Vietnamese not listed in the published language page | API only; no native hide or restore | Free; default quota 1 request per second; vendor states the API will stop after 2026 |
| OpenAI Moderation API | Classifies text and images for harm categories | Multilingual; Vietnamese included in the vendor's multilingual evaluation | API only; the application builds its own workflow | Free endpoint with rate limits |
| Azure AI Content Safety | Classifies text and images for hate, sexual, violence and self-harm categories | Vietnamese not among the eight trained and tested languages | API only; no native hide or restore | 5,000 text records per month free; US$0.38 per 1,000 records on the standard tier |
| Hive Moderation | Text heads for sexual, violence, hate, bullying, promotions, phone numbers and spam; dashboard with review queues | Partial: no hate model for Vietnamese; spam uses pattern matching | API and separately provisioned dashboard; no verified WooCommerce integration | US$0.50 per 1,000 text requests on the public page; production tier requires a yearly contract |
| Bodyguard.ai | Text, image and username moderation with human review | Vietnamese offered on demand through translation to English | API and social integrations | Quote only |
| Besedo (Implio) | Artificial intelligence, rules and human moderation | More than 100 languages claimed; Vietnamese not explicitly listed | API; auto-remove or escalate through rules | Quote only |
| CleanSpeak | API text filtering and moderation queues | Vietnamese not listed in the reviewed language pages | REST API; store hide and restore depends on the integration | Quote only |

The general APIs cover harm detection well, but they leave the workflow to the developer. Most of them do not support Vietnamese for every category. None of them hides or restores reviews on a WooCommerce store by itself. A shop would still need a queue, a policy and an audit trail.

### 2.2.2. Review and anti-spam plugins for WooCommerce

Table 2.5 covers plugins and review apps that connect to an online store (WooCommerce, n.d.; Akismet, n.d.; CleanTalk, n.d.; Yotpo, 2026; Loox, n.d.; Judge.me, 2025). Most of them target spam only. They flag items for a moderator but do not judge toxic language.

*Table 2.5. Review and anti-spam tools for online stores.*

| Product | Moderation offered | Limits | Public price |
|---|---|---|---|
| WooCommerce core reviews | Approve, unapprove, reply, edit, mark spam and bulk moderate; restrict reviews to verified buyers | Manual; no automatic detection of spam or toxic text | Free |
| Akismet | Filters spam on WooCommerce reviews and sends flagged items to the spam folder | Spam only; no toxic categories; Vietnamese accuracy not published | Pro US$9.95 per month for 500 checks; Business US$49.95 per month for 5,000 checks, billed yearly |
| CleanTalk Anti-Spam | Filters spam on WordPress and WooCommerce reviews | Spam only; Vietnamese support not verified | US$12 per year for one website |
| Yotpo Reviews | Collects reviews and provides a moderation workspace with auto-publish rules and sentiment tools | Auto-publishing is not a content safety filter; human moderation on higher tiers only | Starter US$89 per month; Pro US$169 per month for up to 500 orders per month |
| Loox | Review management with manual publish or hide and artificial intelligence flagging on higher plans | Shopify-focused; not a native WooCommerce plugin | From US$14.99 per month; US$49.99 per month with flagging |
| Judge.me | Formerly offered review moderation and spam filtering on WooCommerce | WooCommerce app ended on 31 October 2025 | No current WooCommerce offer |

Store plugins solve part of the problem. They stop spam, but they do not detect toxic language or policy violations. They also leave decisions that need context to a person. A shop that wants both labels must add another tool.

### 2.2.3. Marketplaces used in Vietnam

Table 2.6 summarises review controls on the main marketplaces (Shopee, n.d.; TikTok Shop Vietnam, n.d.; Lazada, n.d.). Sellers cannot hide reviews directly on Shopee or TikTok Shop. Detection logic is not public, so sellers cannot check how a decision was made.

*Table 2.6. Review controls on marketplaces used in Vietnam.*

| Platform | Review controls for sellers | Limits |
|---|---|---|
| Shopee | Reply to reviews and report fraudulent or inappropriate reviews; platform reviews reports | Sellers cannot delete or hide reviews themselves; detection criteria and thresholds are not public |
| TikTok Shop Vietnam | Reply once to a review; report reviews classified as invalid or inaccurate through Product Rating or a support ticket | Sellers cannot hide reviews directly; automated risk control is not public |
| Lazada Vietnam | General seller policy and appeal process | No public Vietnam-specific guide on review reporting or fake-review detection was found |

Marketplaces protect their own buyers, but their tools do not give a shop control over its own reviews. They also do not fit independent stores built on platforms such as WooCommerce.

### 2.2.4. Social listening and analytics platforms

Social listening tools monitor and analyse online feedback. They do not approve, hide or restore reviews on a store. Table 2.7 lists the two Vietnam-related platforms reviewed (YouNet Media, 2024; Buzzmetrics, n.d.).

*Table 2.7. Social listening and analytics platforms.*

| Platform | Function | Relation to review moderation | Public price |
|---|---|---|---|
| YouNet Media SocialHeat | Social listening and sentiment analysis across social networks, news and e-commerce | Monitors and reports; does not control a store's reviews | VND 14,000,000 per month for Basic; VND 24,000,000 per month for Advanced; page dated August 2024 |
| Buzzmetrics | Social listening across social networks, reviews, e-commerce, forums and news | Analysis and alerts only | Quote only |

Social listening answers a different question. It shows a brand what customers say. It does not decide whether one review should stay visible or be hidden. It is therefore not a direct competitor, but it shows that Vietnamese analytics tools are priced for brands, not small shops.

### 2.2.5. PESTEL analysis

Table 2.8 summarises the external factors that affect a moderation product in Vietnam. The legal rows cite the consumer-rights law and the related decrees (Socialist Republic of Vietnam, 2013, 2023, 2024, 2025).

*Table 2.8. PESTEL analysis for ShopShield AI.*

| Factor | Finding | Effect on the product |
|---|---|---|
| Political and legal | The Law on Protection of Consumer Rights No. 19/2023/QH15 forbids blocking or dishonestly displaying consumer reviews, except when a review violates the law or social ethics (Article 10(3)(c) and Article 39(3)(d)). Decree 52/2013/NĐ-CP, amended by Decree 85/2021/NĐ-CP, requires marketplaces to act on illegal content. Decree 147/2024/NĐ-CP sets removal deadlines for social networks. The Law on Personal Data Protection No. 91/2025/QH15 and Decree 356/2025/NĐ-CP apply from 1 January 2026. | Moderation must be reversible, auditable and must not hide legitimate criticism. Phone numbers and account data need protection. The hide and restore design and the retention rules fit this direction. Legal interpretation is outside the project scope. |
| Economic | The e-commerce market is large and growing, while the number of shops with orders fell in 2025 (Table 2.1). | Many small shops need low-cost tools. High hardware or subscription costs limit adoption. |
| Social | Most surveyed shoppers say reviews influence their choice, and many report that fake reviews hurt trust (Table 2.2). | Shops have a clear reason to keep reviews clean. Users expect fair treatment of negative reviews. |
| Technological | Multilingual Transformer models and hosted moderation APIs are widely available. A 4 GB laptop GPU can serve a base-size model. | A small team can train and run a Vietnamese model without cloud infrastructure. |
| Environmental | Model training and GPU inference use electricity. | A small model and batching reduce energy use per event. |

The legal factor is the strongest. It turns fair moderation from a nice feature into a rule. A tool that deletes reviews or hides harsh but honest criticism creates legal risk for the shop. The economic and social factors create demand, and the technology factor makes a small product possible.

### 2.2.6. Porter's Five Forces analysis

Table 2.9 analyses the competitive forces in the market for review moderation for small shops.

*Table 2.9. Porter's Five Forces analysis.*

| Force | Strength | Reason |
|---|---|---|
| Competition among existing products | Medium | Many plugins and APIs exist, but few combine Vietnamese support, two labels, store actions and a review queue |
| Threat of new entrants | High | Pretrained models are public; a small team can build a prototype |
| Threat of substitutes | High | Manual moderation is free but slow; marketplace tools are included with the platform |
| Bargaining power of buyers (shops) | High | Shops pay little, can switch tools easily and compare prices |
| Bargaining power of suppliers (cloud and model providers) | Medium | Hosted APIs can change prices or stop service; open models reduce this risk |

The forces show that a new product must be cheap and easy to start. An open model that runs on a small GPU reduces dependence on API suppliers. A free trial and a clear demonstration address the high buyer power.

### 2.2.7. SWOT analysis of ShopShield AI

Table 2.10 summarises the strengths, weaknesses, opportunities and threats of the product as designed.

*Table 2.10. SWOT analysis of ShopShield AI.*

| | Helpful | Harmful |
|---|---|---|
| Internal | **Strengths:** Vietnamese-first model; two labels; layered pipeline with rules, model and human review; reversible hide and restore; explanations and audit trail; multi-tenant design; runs on a 4 GB GPU | **Weaknesses:** solo project; no real user testing yet; evaluation on a balanced test set; no independent re-evaluation; the review rate is above the design target; no public deployment |
| External | **Opportunities:** legal pressure for fair and transparent moderation; growth of small WooCommerce stores; gaps in Vietnamese support of existing tools; no national benchmark yet | **Threats:** free plugins and marketplace tools; hosted APIs that may add Vietnamese support; fast model changes; public price pages change often; customers may not pay for moderation |

The SWOT shows a focused product with a clear differentiator. The weak points are evidence and adoption. The next step is to state requirements that turn the strengths into measurable checks.

### 2.2.8. Market gap

The comparison shows a clear gap. Store plugins detect spam only. General APIs return scores and leave the workflow to the developer. Most of them do not cover Vietnamese for every category. Marketplaces do not let sellers hide reviews, and listening tools only report. No reviewed product combines these four parts for a small Vietnamese shop: two labels (spam and toxic), a layered pipeline with human review, reversible hide and restore on the store, and an audit trail that fits the consumer-rights law.

## 2.3. System Requirements

This section turns the market gap into requirements for the product. The requirements follow the product scope in the design chapter. Each requirement is checked in the evaluation chapter.

### 2.3.1. Functional requirements

Table 2.11 lists the functional requirements.

*Table 2.11. Functional requirements of ShopShield AI.*

| ID | Requirement |
|---|---|
| FR-1 | The system shall receive reviews from a store through polling or through an API channel. |
| FR-2 | The system shall assign each item one of three decisions: approve, review or hide. |
| FR-3 | The system shall classify two independent labels, toxic and spam, and an item may carry both, one or none. |
| FR-4 | The system shall run cheaper layers first: an empty-text check, moderator overrides and the exact-text cache, tenant rules, duplicate and burst checks, then the model. |
| FR-5 | A review decision shall never hide content; only a hide decision shall act on the store. |
| FR-6 | The system shall hide and restore reviews through the store API and shall never delete or edit them. |
| FR-7 | The system shall send uncertain items to a human review queue with reasons and scores. |
| FR-8 | The system shall let moderators correct decisions and shall remember the correction for identical content. |
| FR-9 | The system shall keep thresholds and modes in a per-tenant policy, not in code. |
| FR-10 | The system shall protect harsh but legitimate low-rating reviews from automatic hiding. |
| FR-11 | The system shall explain each non-approved decision with the words that influenced the score. |
| FR-12 | The system shall record an audit log of policy changes and moderator actions and shall export an audit report. |
| FR-13 | The system shall separate tenants and roles so that one tenant cannot read or change another tenant's data. |

The requirements cover the same chain of work. An incoming review is checked by cheap layers, then by the model, then by the decision rule. Only a confident hide decision changes the store, and a person can undo it.

### 2.3.2. Non-functional requirements

Table 2.12 lists the non-functional requirements and their targets.

*Table 2.12. Non-functional requirements and targets.*

| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Model forward pass on GPU with half precision, batch 16, dynamic padding | 95th-percentile latency of at most 60 ms per batch for a typical review of about 60 tokens |
| NFR-2 | End-to-end event to decision at 20 offered events per second | 95th-percentile latency of at most 3,000 ms |
| NFR-3 | Worker sustained throughput on GPU | At least 50 events per second |
| NFR-4 | CPU fallback with one worker | At least 5 events per second; measured value is reported |
| NFR-5 | Auto-hide precision on validation data | At least 98% for each label |
| NFR-6 | Review rate on the test mix | At most 15% |
| NFR-7 | False-hide rate on legitimate criticism | At most 1% on the available proxy rows |
| NFR-8 | Preprocessing parity | The same cleaning function shall run in training and serving |
| NFR-9 | Privacy | Reviewer emails and phone numbers are not stored; author identifiers are hashed with a tenant salt; review text is removed after the retention period, 90 days by default |
| NFR-10 | Logging | Logs shall contain identifiers, counts, timings and status codes only; never review text, emails, phone numbers or secrets |
| NFR-11 | Deployment | The system shall run on one machine with a database, an API process, a worker and a dashboard; the API process shall not load the model |

The targets are design goals, not results. Chapter 4 reports the measured values against them, including the targets that were missed.

## 2.4. Background Theory

This section explains the models, techniques and metrics used in the project. It describes each idea in general terms. The design choices appear in Chapter 3.

### 2.4.1. Text classification and multi-label learning

Text classification assigns a category to a piece of text. In binary classification, one label is positive and one is negative. In **multi-label classification**, an item can have several labels at once. The model used here has two independent outputs, one for toxic and one for spam. An item can be toxic only, spam only, both or neither.

Each output passes through a sigmoid function, which maps a raw score (logit) to a probability between 0 and 1. The loss is binary cross-entropy with logits. The loss grows when the predicted probability is far from the true label. A **positive weight** multiplies the loss of positive examples. This gives more cost to a missed positive when positives are rarer than negatives. In multi-label learning, the two heads are trained together, so one text updates both outputs.

A decision needs a **threshold**. A probability above the threshold marks the label as positive. Two thresholds per label allow a cautious and a strict decision. An item above the review threshold goes to a person. An item above the hide threshold is hidden automatically.

### 2.4.2. Transformer and BERT

The Transformer is a neural network architecture based on **self-attention** (Vaswani et al., 2017). Self-attention lets each token in a text compare itself with every other token. This captures context and word order over long spans.

BERT is a Transformer encoder pretrained on a large text corpus with two tasks: masked language modelling, which predicts hidden words, and next-sentence prediction (Devlin et al., 2019). Pretraining gives the encoder general knowledge of a language. A small classification head can then be trained on top of it for a target task. The pretrained body and the new head are trained together in **fine-tuning**.

### 2.4.3. Multilingual pretrained encoders

Unicode characters and shared subword units let one model cover several languages. Table 2.13 compares the multilingual encoders considered in this report.

*Table 2.13. Multilingual and Vietnamese pretrained encoders.*

| Model | Pre-training focus | Strength | Limit of interest |
|---|---|---|---|
| mBERT (Devlin et al., 2019) | Masked language modelling on Wikipedia in about 100 languages | Simple baseline; no extra step | Less cross-lingual training than newer models |
| XLM-R (Conneau et al., 2020) | Masked language modelling on large web corpora in 100 languages | Strong cross-lingual transfer | Larger training cost than distilled models |
| InfoXLM (Chi et al., 2021) | Cross-lingual language model with an information-theoretic objective | Strong multilingual transfer | Slower fine-tuning than smaller models |
| DistilBERT multilingual (Sanh et al., 2019) | Distilled from BERT with about half the layers | Small and fast | Lower accuracy than larger models |
| PhoBERT (Nguyen & Nguyen, 2020) | Vietnamese Wikipedia and news | Vietnamese-specific | Needs Vietnamese word segmentation at inference |
| ViSoBERT (Nguyen et al., 2023) | Vietnamese social media text | Fits social media language | Less general than multilingual encoders |

All six models follow the same idea: a large pretrained encoder learns language, and fine-tuning adapts it to the task. Multilingual models avoid a separate model for each language. Vietnamese-specific models focus on one language. Models such as PhoBERT need word segmentation as an extra step, which adds a runtime dependency.

### 2.4.4. Large language model APIs

A large language model can classify text through a prompt. The developer sends text and instructions and receives a label or a score. This approach needs no training data and supports many languages. It also has limits: each call can cost money, the text leaves the system, latency is higher, and the same input may not return the same output. The project therefore does not call an external model by default. This choice keeps costs and data local.

### 2.4.5. Transfer learning and fine-tuning

Transfer learning reuses knowledge from one task for another. A pretrained encoder already knows syntax, common words and some meaning. Fine-tuning then continues training on a smaller labelled dataset with a small learning rate. A **warm-up** period starts the learning rate near zero and raises it slowly. **Weight decay** limits the size of the model weights and helps against overfitting, which is when a model memorises the training rows and loses accuracy on new rows.

Training uses a **batch size**, the number of texts per update step. An **epoch** is one full pass over the training data. The validation set guides model selection. **Early stopping** ends training when validation loss stops improving for a set number of epochs. Keeping the saved model state (**checkpoint**) with the lowest validation loss reduces the risk of choosing an overfitted state.

### 2.4.6. Data cleaning, augmentation and label imbalance

Raw review text contains HTML tags, repeated characters, extra spaces and unicode noise. Cleaning removes these artefacts. The same cleaning function must run in training and serving. If the two differ, the model sees a different text distribution in production than in training.

Data augmentation creates new training rows from existing ones. One simple method adds an unaccented copy of a Vietnamese text, which makes the model robust to missing diacritics. Augmented rows belong to the training set only. Adding them to validation or test would inflate the scores.

Sources also differ in label quality. **Weak labels** come from heuristics or distant supervision, and **synthetic labels** come from generated text. Both are cheaper than expert labels but noisier. Source caps and label-quality fields keep these rows under control. Dataset splits must be group-disjoint: rows from one source group stay in one split, so near-copies cannot appear on both sides.

### 2.4.7. Probability calibration

A classifier can rank items well and still give over-confident probabilities. **Calibration** makes the predicted probability match the observed frequency. For example, among items scored 0.80, about 80% should be positive. **Temperature scaling** divides the logits by one fitted value before the sigmoid (Guo et al., 2017). It changes probabilities but keeps the ranking, so the area under the curve does not change.

**Expected calibration error** (ECE) measures the average gap between predicted probability and observed frequency across probability bins. A lower ECE means better calibration. Calibration matters when policy thresholds apply directly to probabilities, as they do in this system.

### 2.4.8. Evaluation metrics

Table 2.14 defines the metrics used in the report. The evaluation section applies them in two views: model-only and system-level.

*Table 2.14. Evaluation metrics and their meaning.*

| Metric | Definition | Use |
|---|---|---|
| Precision | True positives divided by all predicted positives | Safety: share of flags that are correct |
| Recall | True positives divided by all real positives | Coverage: share of violations found |
| F1 | Harmonic mean of precision and recall | Balance between the two |
| Macro F1 | Average of the F1 of the toxic label and the F1 of the spam label | Overall model quality across labels |
| PR-AUC | Area under the precision–recall curve over all thresholds (Davis & Goadrich, 2006) | Quality of ranking for rare positives |
| ROC-AUC | Probability that a positive item scores higher than a negative item | Threshold-free ranking quality |
| ECE | Average gap between predicted probability and observed frequency | Calibration quality |
| Latency | Time to process a request; reported at the median and the 95th percentile | Responsiveness |
| Throughput | Items or events processed per second | Capacity |
| GPU memory | Peak memory used during inference | Hardware requirement |

Precision and recall trade off against each other as the threshold moves. A low threshold catches more violations and produces more false alarms. F1 combines both into one number, and macro F1 weighs the two labels equally (Sokolova & Lapalme, 2009). PR-AUC and ROC-AUC summarise quality over all thresholds. In this project, auto-hide precision is the main safety measure and catch recall is the main coverage measure. Latency and throughput describe whether the system can keep pace with a shop's review stream.

### 2.4.9. Supporting techniques

**Near-duplicate detection.** Review text is normalised into a compact key. Shingles are short character sequences taken from the key. **SimHash** reduces the shingles to a fixed-size 64-bit fingerprint (Charikar, 2002). Two texts are near-duplicates when their fingerprints differ in a few bits, measured by Hamming distance. The method finds copy-paste spam without storing every full text.

**Burst detection.** A burst is a set of posts from the same author in a short time window. The system counts recent items per author. A count that reaches the configured limit adds a review signal for spam.

**Word-occlusion explanation.** To find the words that influenced a prediction, the system removes one word at a time and measures how much the probability drops (Zeiler & Fergus, 2014). The words with the largest drop are shown to the moderator. The list shows model sensitivity, not proof of guilt.

**Layered decisions.** Cheap layers handle easy cases first. Rules and duplicate checks can resolve items without running the model. The model runs on the rest. A decision rule combines the signals and applies guards, such as the low-rating guard that keeps harsh but legitimate criticism out of automatic hiding. Each decision records the layer and the reasons that produced its severity.

## 2.5. Summary

The market is large, and buyers rely on reviews. Fake reviews and toxic comments are real problems, but Vietnam has no public national rate. Existing tools cover only part of the chain. The consumer-rights law favours reversible, auditable moderation. Requirements and targets follow from this gap. Pretrained multilingual encoders, fine-tuning, calibration and clear metrics provide the tools to build and measure the product.
