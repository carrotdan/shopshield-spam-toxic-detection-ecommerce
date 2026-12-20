# Title Page

**Vietnam–Korea University of Information and Communication Technology**

**Faculty of Computer Science**

---

**GRADUATION REPORT**

**STARTUP AND INNOVATION ORIENTATION**

# ShopShield AI: An Automated System for Filtering Spam and Toxic Content in E-commerce

**Student:** Nguyễn Xuân Phúc

**Student ID:** 22AD038

**Supervisor:** ThS. Nguyễn Ngọc Huyền Trân

**Class:** 22AD

**Academic year:** 2022–2027

**Da Nang, December 2026**

---

# Supervisor's Comments

**[TO BE ADDED: supervisor's assessment of the report. Leave space for handwritten or typed comments.]**

Da Nang, December 2026

Supervisor

*(signature and full name)*

ThS. Nguyễn Ngọc Huyền Trân

---

# Acknowledgements

I would like to thank my supervisor, ThS. Nguyễn Ngọc Huyền Trân, for her guidance and comments during this project. I also thank the lecturers of the Faculty of Computer Science at Vietnam–Korea University of Information and Communication Technology for their teaching during my studies. I am grateful to my family and friends for their support. **[TO BE ADDED: edit personal details before submission.]**

---

# Contents

Page numbers: **[TO BE ADDED: generated from the final document layout]**

## Table of Contents

- Supervisor's Comments
- Acknowledgements
- List of Abbreviations
- List of Tables
- List of Figures
- Executive Summary
- **Chapter 1. Introduction**
  - 1.1. Motivation
  - 1.2. Objectives and Contributions
  - 1.3. Target Users and Scope
  - 1.4. Practical Significance
- **Chapter 2. Literature Review and Background**
  - 2.1. Overview of the Field
  - 2.2. Market and Competitor Analysis
  - 2.3. System Requirements
  - 2.4. Background Theory
  - 2.5. Summary
- **Chapter 3. Product Design and Development**
  - 3.1. System Architecture
  - 3.2. Database Design
  - 3.3. Functional Design
  - 3.4. User Interface and User Experience Design
  - 3.5. Technologies Used
  - 3.6. Building the Minimum Viable Product
- **Chapter 4. Deployment and Business Models**
  - 4.1. Deployment Results
  - 4.2. Testing and Evaluation
  - 4.3. Effectiveness Analysis
  - 4.4. Startup and Commercialisation Direction
- **Chapter 5. Conclusion and Product Roadmap**
  - 5.1. Main Results and Innovation Value
  - 5.2. Limitations
  - 5.3. Recommendations and Product Roadmap
  - 5.4. Closing Remarks
- References
- Appendices **[TO BE ADDED]**

## List of Abbreviations

| Abbreviation | Full form |
|---|---|
| AI | Artificial Intelligence |
| API | Application Programming Interface |
| AUC | Area Under the Curve |
| BERT | Bidirectional Encoder Representations from Transformers |
| CPU | Central Processing Unit |
| CSV | Comma-Separated Values |
| CUDA | Compute Unified Device Architecture |
| ECE | Expected Calibration Error |
| F1 | Harmonic mean of precision and recall |
| GMV | Gross Merchandise Value |
| GPU | Graphics Processing Unit |
| HMAC | Hash-based Message Authentication Code |
| HTML | HyperText Markup Language |
| HTTP | HyperText Transfer Protocol |
| JWT | JSON Web Token |
| LLM | Large Language Model |
| mBERT | Multilingual BERT |
| MVP | Minimum Viable Product |
| NFKC | Unicode Normalization Form KC |
| ONNX | Open Neural Network Exchange |
| PESTEL | Political, Economic, Social, Technological, Environmental and Legal |
| PR-AUC | Precision–Recall Area Under the Curve |
| REST | Representational State Transfer |
| ROC-AUC | Receiver Operating Characteristic Area Under the Curve |
| SHA-256 | Secure Hash Algorithm 256-bit |
| SWOT | Strengths, Weaknesses, Opportunities and Threats |
| UI | User Interface |
| URL | Uniform Resource Locator |
| UX | User Experience |
| XLM-R | Cross-lingual Language Model – RoBERTa |

## List of Tables

- Table 1.1. Specific objectives and where they are reported
- Table 1.2. User roles and main permissions
- Table 2.1. Main indicators of the Vietnamese e-commerce market
- Table 2.2. Evidence on fake reviews, spam and harmful content
- Table 2.3. Families of content moderation methods
- Table 2.4. General content-moderation APIs
- Table 2.5. Review and anti-spam tools for online stores
- Table 2.6. Review controls on marketplaces used in Vietnam
- Table 2.7. Social listening and analytics platforms
- Table 2.8. PESTEL analysis for ShopShield AI
- Table 2.9. Porter's Five Forces analysis
- Table 2.10. SWOT analysis of ShopShield AI
- Table 2.11. Functional requirements of ShopShield AI
- Table 2.12. Non-functional requirements and targets
- Table 2.13. Multilingual and Vietnamese pretrained encoders
- Table 2.14. Evaluation metrics and their meaning
- Table 3.1. Components of the system and their responsibilities
- Table 3.2. Database tables grouped by purpose
- Table 3.3. Decisions and their external effects
- Table 3.4. Moderation layers and their outputs
- Table 3.5. Evidence-based threshold adjustments
- Table 3.6. Default tenant policy values
- Table 3.7. Main API endpoint groups
- Table 3.8. Feedback state transitions
- Table 3.9. Dashboard screens and access roles
- Table 3.10. Technologies, versions and roles
- Table 3.11. MVP capability areas
- Table 3.12. Splits of the final unified dataset
- Table 3.13. Comparison of the four models on the balanced test set
- Table 4.1. Usage cases on the demo store
- Table 4.2. Model-only metrics on Vietnamese real rows
- Table 4.3. System-level decisions on Vietnamese real rows
- Table 4.4. Contribution of the pipeline layers on Vietnamese real rows
- Table 4.5. Inference benchmark of InfoXLM-base on the RTX 3050 Ti Laptop GPU
- Table 4.6. Load test results with the final model on the GPU worker
- Table 4.7. Manual moderation compared with ShopShield AI
- Table 4.8. Hypotheses to test in the pilot stage
- Table 4.9. Business Model Canvas for ShopShield AI
- Table 4.10. Illustrative service packages for ShopShield AI

## List of Figures

- Figure 3.1. System architecture of ShopShield AI
- Figure 3.2. Backend and worker components, their modules and their shared database
- Figure 3.3. Sequence of messages for ingestion, moderation, external actions and moderator feedback
- Figure 3.4. Queue, retry and failure flow for events, external actions and store channels
- Figure 3.5. Deployment view of the ShopShield stack and the WooCommerce demo stack on one host
- Figure 3.6. Entity–relationship diagram of ShopShield AI (key columns only)
- Figure 3.7. Event, review and action lifecycles, including moderator overrides and retry paths
- Figure 3.8. Moderation pipeline from event claim to final decision, with early exits and guards
- Figure 3.9. API groups and the dashboard screens that use them, with access roles
- Figure 3.10. Dashboard overview screen (screenshot) **[TO BE ADDED]**
- Figure 3.11. Review queue with detail drawer and highlighted explanation words (screenshot) **[TO BE ADDED]**
- Figure 3.12. Playground pipeline trace (screenshot) **[TO BE ADDED]**
- Figure 3.13. Training data preparation pipeline, from the 16 sources to the three group-disjoint splits
- Figure 3.14. Training, calibration, model selection and export of the served InfoXLM-base model
- Figure 3.15. Comparison of the four models on the balanced test set: (a) macro F1, toxic F1 and spam F1; (b) macro F1 by language
- Figure 3.16. Training and validation curves of the four models: (a) training loss; (b) validation loss; (c) validation macro F1
- Figure 4.1. Model-only confusion matrices of InfoXLM-base at the review threshold on the Vietnamese real rows: (a) toxic; (b) spam
- Figure 4.2. Decision workload and saved error cases on the Vietnamese real rows: (a) decision counts; (b) error cases by label and type
- Figure 4.3. Model inference throughput and load-test latency against targets: (a) throughput by batch size; (b) end-to-end p95 latency by offered rate
