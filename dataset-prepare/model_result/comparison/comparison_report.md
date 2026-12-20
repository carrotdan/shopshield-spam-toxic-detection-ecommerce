# So sánh các model moderation

Sinh tự động bởi `compare_models.py` từ `model_result/history_*` và `model_result/export_current_*`.

## Kết luận

**Model tốt nhất: InfoXLM-base** — test macro F1 **0.9517**, toxic F1 **0.9384**, spam F1 **0.9651**.

Model xếp thứ hai là **XLM-RoBERTa-base**, kém **0.0096** macro F1.

Cách chọn: ưu tiên `test_macro_f1`, sau đó `min_lang_macro_f1` (ngôn ngữ yếu hơn), rồi `toxic_f1`, `roc_auc_toxic` và cuối cùng là thời gian train. Với kết quả hiện tại, InfoXLM-base dẫn đầu ở cả macro F1 tổng, toxic F1, spam F1 và cả hai ngôn ngữ, nên lựa chọn này không phụ thuộc vào tie-breaker.

## Bảng xếp hạng

| # | Model | Macro F1 | Toxic F1 | Spam F1 | Macro F1 ngôn ngữ yếu nhất | Train (phút) |
|---|---|---|---|---|---|---|
| 1 | InfoXLM-base | 0.9517 | 0.9384 | 0.9651 | 0.9279 | 362.3 |
| 2 | XLM-RoBERTa-base | 0.9421 | 0.9212 | 0.9630 | 0.9168 | 203.3 |
| 3 | mBERT | 0.9375 | 0.9193 | 0.9556 | 0.9085 | 181.4 |
| 4 | DistilBERT multilingual | 0.9308 | 0.9119 | 0.9497 | 0.9014 | 98.1 |

## Chi tiết test metrics

| Model | Toxic P | Toxic R | Toxic F1 | Spam P | Spam R | Spam F1 | Macro F1 | ROC-AUC toxic | ROC-AUC spam |
|---|---|---|---|---|---|---|---|---|---|
| InfoXLM-base | 0.9363 | 0.9404 | 0.9384 | 0.9649 | 0.9652 | 0.9651 | 0.9517 | 0.9920 | 0.9972 |
| XLM-RoBERTa-base | 0.9064 | 0.9365 | 0.9212 | 0.9591 | 0.9669 | 0.9630 | 0.9421 | 0.9896 | 0.9964 |
| mBERT | 0.8994 | 0.9402 | 0.9193 | 0.9613 | 0.9500 | 0.9556 | 0.9375 | 0.9884 | 0.9957 |
| DistilBERT multilingual | 0.9080 | 0.9158 | 0.9119 | 0.9606 | 0.9389 | 0.9497 | 0.9308 | 0.9868 | 0.9944 |

## Theo ngôn ngữ

| Model | Macro F1 (en) | Macro F1 (vi) |
|---|---|---|
| InfoXLM-base | 0.9749 | 0.9279 |
| XLM-RoBERTa-base | 0.9668 | 0.9168 |
| mBERT | 0.9656 | 0.9085 |
| DistilBERT multilingual | 0.9591 | 0.9014 |

## Hiệu quả train

| Model | LR | Best epoch | Epochs chạy | Train (phút) | Threshold toxic | Threshold spam |
|---|---|---|---|---|---|---|
| InfoXLM-base | 0.000020 | 5 | 7/10 | 362.3 | 0.7199 | 0.7627 |
| XLM-RoBERTa-base | 0.000020 | 2 | 4/10 | 203.3 | 0.8292 | 0.7364 |
| mBERT | 0.000020 | 2 | 4/10 | 181.4 | 0.5981 | 0.7997 |
| DistilBERT multilingual | 0.000030 | 2 | 4/10 | 98.1 | 0.8400 | 0.8747 |

## Hình ảnh

- ![](loss_curves.png)
- ![](val_macro_f1_curves.png)
- ![](test_metrics.png)
- ![](per_language_f1.png)
- ![](confusion_matrices.png)
- ![](per_source_f1.png)

## Ghi chú

- Test set: 12,339 dòng cân bằng 3 lớp clean/toxic_only/spam_only. Điểm số mang tính benchmark nội bộ, chưa đại diện phân phối thực tế.
- Test metrics được tính lại từ logits trong `export_current_*/test_v1.csv`; nhãn đầy đủ lấy từ `dataset_unified/test.csv` theo đúng thứ tự dòng, threshold lấy từ `training_history.json`.
- Breakdown theo source dùng mask nhãn gốc (`y_* != -1`), nên source không annotate task nào thì task đó là `—`/NaN thay vì bị tính F1 = 0.
- `Macro F1` = trung bình F1 của hai task toxic và spam.
- Các nguồn single-task vẫn có nhãn task còn lại được điền 0 trong dataset hiện tại, nên kết quả vẫn có thể lạc quan do học shortcut theo source/domain.
- Chưa có mẫu `both` (toxic + spam) trong train/val/test, nên chưa đánh giá được khả năng dự đoán đồng thời hai nhãn.
- Báo cáo đầy đủ do người dùng cung cấp nằm ở `../FULL_RESULTS.md`.
