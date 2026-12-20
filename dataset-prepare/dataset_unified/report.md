# Unified dataset report (balanced mode)

- Mode: **balanced** (env `DATASET_MODE`)
- Seed: 42
- Split target: **train 80% / val 10% / test 10%** (final, after train-only augmentation)
- Actual final split: train 98,706 (80.00%) / val 12,337 (10.00%) / test 12,339 (10.00%); total 123,382
- Actual balanced class target: 35,645 each (limited by toxic_only); vi toxic_only prioritized slightly after augmentation (final vi share 50.8%)
- Planned total after `both`: 131,382; remaining to 200,000: 68,618
- `LLMBoth` loaded: False; files: []
- ViHSD toxic rows in train: 3,951 (repeat=1; added 0 copies of 3,951 original rows)
- Unaccented augmentation (train only): 16,447 added rows (50% of 35,176 vi rows; dropped 2 duplicate text, 80 val/test leak; aug=unaccented)

## Final counts per split

| Split | Rows | Share | clean | toxic_only | spam_only | vi | en |
|---|---:|---:|---:|---:|---:|---:|---:|
| train | 98,706 | 80.00% | 33,308 | 32,776 | 32,622 | 51,623 | 47,083 |
| val | 12,337 | 10.00% | 4,164 | 4,095 | 4,078 | 6,451 | 5,886 |
| test | 12,339 | 10.00% | 4,164 | 4,097 | 4,078 | 6,454 | 5,885 |

## Current counts per (lang, class)

| Lang | Class | train_base | train (final) | val | test | available pool | target |
|---|---|---:|---:|---:|---:|---:|---:|
| vi | clean | 13,059 | 19,050 | 2,381 | 2,382 | 83,567 | 17,822 |
| vi | toxic_only | 11,335 | 16,658 | 2,081 | 2,082 | 15,498 | 15,498 |
| vi | spam_only | 10,782 | 15,915 | 1,989 | 1,990 | 14,761 | 14,761 |
| vi | both | 0 | 0 | 0 | 0 | 0 | 0 |
| en | clean | 14,258 | 14,258 | 1,783 | 1,782 | 124,504 | 17,823 |
| en | toxic_only | 16,118 | 16,118 | 2,014 | 2,015 | 59,511 | 20,147 |
| en | spam_only | 16,707 | 16,707 | 2,089 | 2,088 | 26,354 | 20,884 |
| en | both | 0 | 0 | 0 | 0 | 0 | 0 |

- `clean`, `toxic_only`, `spam_only` each target **35,645** base rows (limited by toxic_only). After train-only augmentation, final toxic_only: vi 20,821 vs en 20,147 (vi share 50.8%; prioritized slightly).
- clean/spam are split 50/50 vi/en where availability allows.
- `both` target = 4,000 vi + 4,000 en from `both_dataset.csv` (source `LLMBoth`). If absent, `both` = 0.

## VOZ cap

- VOZ-HSD max share = 50% of vi toxic_only; VOZ rows kept: 7,749 / 11,062 (dropped 3,313); non-VOZ vi toxic = 7,749.
- VOZ / non-VOZ vi toxic_only are split separately with the same per-split ratio so each split stays <= 50% VOZ.

## LLM quality filter

Rules: too short/few words, symbol-heavy, repeated chars >=5, repeated words, low unique-word ratio, spaced single letters, artifact 'chất vải', chat template markers.
- ViSpamLLM: kept 9,609 / 10,000 (removed 391)
- ViHamLLM: kept 9,575 / 10,011 (removed 436)

## Source distribution in train

| Source | Lang | Rows |
|---|---|---:|
| Jigsaw | en | 21,163 |
| FakeReviews | en | 14,660 |
| ViSpamLLM | vi | 10,590 |
| ViHSD | vi | 9,664 |
| VOZ-HSD | vi | 8,438 |
| ViSpamReviews | vi | 8,427 |
| Deysi | en | 5,855 |
| ViCTSD | vi | 3,604 |
| AmazonReviews | en | 3,524 |
| ViSFD | vi | 2,658 |
| vne_dataset | vi | 2,639 |
| ViHamLLM | vi | 2,530 |
| ShopeeReviews | vi | 2,470 |
| SMSSpam | en | 1,881 |
| ShopeeReviewsUnaccented | vi | 602 |
| VITHSD | vi | 1 |

## Source distribution in test

| Source | Rows |
|---|---:|
| Jigsaw | 2,688 |
| FakeReviews | 1,831 |
| ViSpamLLM | 1,254 |
| ViHSD | 1,223 |
| ViSpamReviews | 1,107 |
| VOZ-HSD | 1,054 |
| Deysi | 715 |
| AmazonReviews | 431 |
| ViCTSD | 426 |
| ViSFD | 339 |
| vne_dataset | 324 |
| ViHamLLM | 312 |
| ShopeeReviews | 277 |
| SMSSpam | 220 |
| ShopeeReviewsUnaccented | 138 |

## Cleaning / leakage checks

- Raw rows: 343,318
- Empty text dropped: 3
- Exact duplicate rows removed: 15,807
- Duplicate texts with conflicting labels: 1,809
- train_val_group_overlap: 0
- train_test_group_overlap: 0
- val_test_group_overlap: 0
- train_val_exact_text_overlap: 0
- train_test_exact_text_overlap: 0
- val_test_exact_text_overlap: 0

## Split design

- Group-disjoint stratified split: same near-duplicate group (accent-stripped text hash; Amazon grouped by reviewerID) always lands in one split.
- Per-stratum split fraction is solved so that final train (including train-only ViHSD repeat + unaccented augmentation) is 80%, val 10%, test 10%.
- Val/test never contain augmented rows; augmented texts are checked against val/test for exact overlap.
- VITHSD overlaps VIHSD 10,000/10,001 rows; priority dedup keeps ViHSD labels.
- `origin` marks weak (VOZ-HSD), synthetic (vne_dataset), llm (ViSpamLLM, ViHamLLM, FakeReviews CG fake reviews), unknown (Deysi), human (others incl. FakeReviews OR real reviews).

## Label mapping

- **ViCTSD**: toxic = Toxicity >= 1; spam = 0
- **VIHSD**: toxic = label_id in {1,2} (subtype offensive/toxic); spam = 0
- **VITHSD**: toxic = max(5 aspects) >= 2 (mostly duplicate of VIHSD); spam = 0
- **VOZ-HSD**: toxic = labels == 1, weak label, capped at 50% of vi toxic_only; spam = 0
- **vne_dataset**: toxic = label == 'toxic' (synthetic-style); spam = 0
- **ViSpamReviews**: spam = Label != 0 (subtype type_<SpamLabel>); toxic = 0
- **ViSFD**: clean; toxic = 0, spam = 0
- **ShopeeReviews/ShopeeReviewsUnaccented**: clean; toxic = 0, spam = 0
- **AmazonReviews**: clean (class is sentiment, not spam); toxic = 0, spam = 0
- **Jigsaw**: toxic = target >= 0.5 (subtype from 5 subtype cols >= 0.5); spam = 0
- **Deysi**: spam = label == spam; toxic = 0
- **SMSSpam**: spam = label == 1; toxic = 0
- **ViSpamLLM**: LLM-generated, filtered; spam = label == spam; toxic = 0
- **ViHamLLM**: LLM-generated, filtered; clean; toxic = 0, spam = 0
- **FakeReviews**: Flowerly modern-fake-reviews (base) Amazon product reviews: label CG = fake review/spam (origin llm), OR = real review/clean (origin human); toxic = 0
- **LLMBoth**: LLM-generated `both` (toxic = 1, spam = 1, origin llm), produced by generate_both_llm.ipynb; filtered by LLM heuristic filter
