# Full test results — 4 moderation models

Nguồn: kết quả test trên tập `dataset_unified/test.csv` (12,339 dòng, cân bằng 3 lớp clean/toxic_only/spam_only), threshold tối ưu riêng cho từng task trên valid set.

## Bảng tổng hợp

| Model | Toxic F1 | Toxic Precision | Toxic Recall | Spam F1 | Spam Precision | Spam Recall | Macro F1 | ROC-AUC Toxic | ROC-AUC Spam | Macro F1 (en) | Macro F1 (vi) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| XLM-RoBERTa-base | 0.9212 | 0.9064 | 0.9365 | 0.9630 | 0.9591 | 0.9669 | 0.9421 | 0.9896 | 0.9964 | 0.9668 | 0.9168 |
| mBERT | 0.9193 | 0.8994 | 0.9402 | 0.9556 | 0.9613 | 0.9500 | 0.9375 | 0.9884 | 0.9957 | 0.9656 | 0.9085 |
| InfoXLM-base | **0.9384** | **0.9363** | 0.9404 | **0.9651** | 0.9649 | **0.9652** | **0.9517** | **0.9920** | **0.9972** | **0.9749** | **0.9279** |
| DistilBERT multilingual | 0.9119 | 0.9080 | 0.9158 | 0.9497 | 0.9606 | 0.9389 | 0.9308 | 0.9868 | 0.9944 | 0.9591 | 0.9014 |

**Kết luận nhanh:** InfoXLM-base đứng đầu toàn bộ các chỉ số chính, kể cả macro F1 tổng, F1 toxic, F1 spam và cả hai ngôn ngữ. XLM-RoBERTa-base đứng thứ hai. DistilBERT nhanh nhất nhưng thấp hơn InfoXLM khoảng 2.1 điểm macro F1.

---

## XLM-RoBERTa-base

```text
================================================================================
TOXIC CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9679    0.9520    0.9599      8242
           1     0.9064    0.9365    0.9212      4097

    accuracy                         0.9468     12339
   macro avg     0.9372    0.9442    0.9406     12339
weighted avg     0.9475    0.9468    0.9470     12339


================================================================================
SPAM CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9836    0.9797    0.9816      8261
           1     0.9591    0.9669    0.9630      4078

    accuracy                         0.9754     12339
   macro avg     0.9714    0.9733    0.9723     12339
weighted avg     0.9755    0.9754    0.9755     12339


Overall Macro F1 (multi-label, sklearn): 0.9421

ROC-AUC Toxic: 0.9896
ROC-AUC Spam : 0.9964

================================================================================
PER-LANGUAGE BREAKDOWN
================================================================================

[lang=en] n=5885
  Toxic F1  : 0.9400
  Spam  F1  : 0.9935
  Macro F1  : 0.9668

[lang=vi] n=6454
  Toxic F1  : 0.9024
  Spam  F1  : 0.9312
  Macro F1  : 0.9168
```

## mBERT

```text
================================================================================
TOXIC CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9696    0.9477    0.9585      8242
           1     0.8994    0.9402    0.9193      4097

    accuracy                         0.9452     12339
   macro avg     0.9345    0.9440    0.9389     12339
weighted avg     0.9463    0.9452    0.9455     12339


================================================================================
SPAM CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9754    0.9811    0.9783      8261
           1     0.9613    0.9500    0.9556      4078

    accuracy                         0.9708     12339
   macro avg     0.9684    0.9655    0.9669     12339
weighted avg     0.9708    0.9708    0.9708     12339


Overall Macro F1 (multi-label, sklearn): 0.9375

ROC-AUC Toxic: 0.9884
ROC-AUC Spam : 0.9957

================================================================================
PER-LANGUAGE BREAKDOWN
================================================================================

[lang=en] n=5885
  Toxic F1  : 0.9386
  Spam  F1  : 0.9926
  Macro F1  : 0.9656

[lang=vi] n=6454
  Toxic F1  : 0.9005
  Spam  F1  : 0.9165
  Macro F1  : 0.9085
```

## InfoXLM-base

```text
================================================================================
TOXIC CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9703    0.9682    0.9693      8242
           1     0.9363    0.9404    0.9384      4097

    accuracy                         0.9590     12339
   macro avg     0.9533    0.9543    0.9538     12339
weighted avg     0.9590    0.9590    0.9590     12339


================================================================================
SPAM CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9828    0.9827    0.9827      8261
           1     0.9649    0.9652    0.9651      4078

    accuracy                         0.9769     12339
   macro avg     0.9739    0.9739    0.9739     12339
weighted avg     0.9769    0.9769    0.9769     12339


Overall Macro F1 (multi-label, sklearn): 0.9517

ROC-AUC Toxic: 0.9920
ROC-AUC Spam : 0.9972

================================================================================
PER-LANGUAGE BREAKDOWN
================================================================================

[lang=en] n=5885
  Toxic F1  : 0.9576
  Spam  F1  : 0.9921
  Macro F1  : 0.9749

[lang=vi] n=6454
  Toxic F1  : 0.9194
  Spam  F1  : 0.9363
  Macro F1  : 0.9279
```

## DistilBERT multilingual

```text
================================================================================
TOXIC CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9580    0.9539    0.9559      8242
           1     0.9080    0.9158    0.9119      4097

    accuracy                         0.9412     12339
   macro avg     0.9330    0.9348    0.9339     12339
weighted avg     0.9414    0.9412    0.9413     12339


================================================================================
SPAM CLASSIFICATION REPORT
================================================================================
              precision    recall  f1-score   support

           0     0.9702    0.9810    0.9756      8261
           1     0.9606    0.9389    0.9497      4078

    accuracy                         0.9671     12339
   macro avg     0.9654    0.9600    0.9626     12339
weighted avg     0.9670    0.9671    0.9670     12339


Overall Macro F1 (multi-label, sklearn): 0.9308

ROC-AUC Toxic: 0.9868
ROC-AUC Spam : 0.9944

================================================================================
PER-LANGUAGE BREAKDOWN
================================================================================

[lang=en] n=5885
  Toxic F1  : 0.9283
  Spam  F1  : 0.9899
  Macro F1  : 0.9591

[lang=vi] n=6454
  Toxic F1  : 0.8961
  Spam  F1  : 0.9068
  Macro F1  : 0.9014
```

---

## Ghi chú

- `Macro F1` trong báo cáo là trung bình F1 của hai task `toxic` và `spam` (multi-label), khớp với `Overall Macro F1 (multi-label, sklearn)`.
- Test set đang cân bằng 33/33/33 cho clean/toxic_only/spam_only; điểm số không đại diện trực tiếp cho phân phối thực tế ngoài production.
- Các nguồn single-task vẫn có nhãn task còn lại được điền 0 trong dataset hiện tại, nên vẫn còn nguy cơ học shortcut theo source/domain.
- Chưa có mẫu `both` (toxic + spam) trong train/val/test, nên các chỉ số trên chưa đánh giá được khả năng dự đoán đồng thời hai nhãn.
- Báo cáo so sánh tự động (bảng xếp hạng, hình vẽ, chọn model tốt nhất): `model_result/comparison/comparison_report.md`, sinh bởi `compare_models.py`.
