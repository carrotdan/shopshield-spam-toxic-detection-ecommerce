# Danh sách việc còn thiếu và các điểm cần quyết định

Ngày lập: 19/12/2026
Phạm vi: bản nháp các chương 1–5 (`final_reports/draft/`) và các báo cáo nguồn trong `reports/`.
Trạng thái: **chưa sửa nội dung nào của báo cáo**. Tài liệu này chỉ liệt kê và giải thích để bạn quyết định.

## 0. Tóm tắt

Có **18 việc** còn thiếu hoặc chưa chính xác, chia làm ba nhóm:

| Nhóm | Nội dung | Số việc |
|---|---|---:|
| A | Kết quả trong Chương 4 đang dựa trên thiết lập chưa có hoặc chưa đủ | 5 |
| B | Điều kiện đo chưa đủ hoặc thiếu số đo | 6 |
| C | Dữ liệu và bằng chứng cần bổ sung (phần lớn là `[TO BE ADDED]`) | 7 |

Ngoài ra bản nháp còn **17 chỗ `[TO BE ADDED]`** (chi tiết ở Phụ lục A).

### Bảng tổng hợp

| Mã | Vấn đề ngắn | Vị trí | Cách xử lý đề xuất | Bạn chọn |
|---|---|---|---|---|
| A1 | Dòng "Rules only" ở Bảng 4.4 chưa đo được rules layer | 4.2.5, 4.2.1, 5.1.2 | Sửa chữ + (nếu kịp) chạy lại với rule mẫu | |
| A2 | Các tầng L1.5 chưa chạy; tên "full pipeline" chưa đúng | 4.2.5, 4.2.4, 5.1.2 | Sửa chữ | |
| A3 | Đánh giá chính dùng policy mặc định, không phải policy production | 4.2.1, 5.2.2 | Chạy lại hoặc ghi rõ limitation | |
| A4 | Low-rating guard không được chạy trong đánh giá chính | 4.2.2, 5.2.2 | Ghi limitation, đo bổ sung nếu dữ liệu có rating | |
| A5 | Split identifier dùng chung, chưa loại trừ rò rỉ | 4.2.1, 5.2.2 | Giữ limitation hoặc làm split độc lập | |
| B1 | NFR-7 chưa khẳng định được ngưỡng ≤ 1% | 4.2.2, 5.2.2 | Giữ limitation, tăng mẫu nếu kịp | |
| B2 | NFR-4 (CPU fallback) không có số đo | 2.3.2, 4.3.3 | Đo hoặc ghi limitation | |
| B3 | Backlog mặc định 200 trượt mục tiêu latency | 4.2.8, 5.2.3 | Giữ disclosure; đo bổ sung nếu kịp | |
| B4 | So sánh 4 model chỉ 1 lần chạy, 1 seed | 4.3.1 | Giữ disclosure | |
| B5 | 10 giây/item là giả định, chưa đo | 4.3.2, 5.2.4 | Giữ disclosure | |
| B6 | Chi phí hosting/1.000 event chưa tính | 4.3.3, 5.3.2 | Tính khi có giá hosting | |
| C1 | Chưa kiểm nhãn tay 100 ca lỗi | 4.2.6 | Tác giả kiểm | |
| C2 | Chưa có pilot/user feedback; 4 giả thuyết chưa kiểm | 4.2.10, 4.4.1 | Pilot nếu kịp; nếu không giữ nguyên | |
| C3 | Chưa có case study audit trên shop thật (tùy chọn) | 4.1.2 | Có thể bỏ hoặc thay bằng demo | |
| C4 | Chưa có ảnh chụp màn hình | 3.4.2, 4.1.2 | Tác giả chụp | |
| C5 | Chưa có kết quả UX test/bình luận người dùng | 3.4.3 | Bỏ hoặc bổ sung nếu có | |
| C6 | Chi tiết môi trường deployment nếu khác máy đánh giá | 3.1.5 | Xác nhận và điền | |
| C7 | Phần bìa/TOC: nhận xét GVHD, lời cảm ơn, số trang, appendices | 00_title_and_toc | Điền trước khi nộp | |

Cách đọc mỗi mục dưới đây:
- **Báo cáo đang viết gì**: trích câu chữ và vị trí.
- **Vì sao đây là vấn đề**: giải thích để bạn nắm rủi ro khi bảo vệ.
- **Nguồn hiện có**: số liệu lấy từ đâu.
- **Các lựa chọn**: phương án và hệ quả.
- **Khuyến nghị** và **Cần gì**.

---

## 1. Nhóm A — Kết quả đang dựa trên thiết lập chưa có hoặc chưa đủ

### A1. Dòng "Rules only" ở Bảng 4.4 chưa đo được rules layer (vấn đề bạn nêu)

**Vị trí:** mục 4.2.5 (Bảng 4.4 và hai câu sau bảng), mục 4.2.1 (câu "the rules layer with an empty tenant rule set"), Chương 5 mục 5.1.2 ý số 2.

**Báo cáo đang viết gì:**
- Bảng 4.4 có ba dòng: "Rules only", "Model only", "Rules and model (full pipeline)".
- Dòng "Rules only" ghi: spam auto-hide precision 0.0%, spam auto-hide recall 0.0%, spam catch recall 3.5%, toxic auto-hide precision 0.0%, toxic catch recall 0.1%.
- Sau bảng: "Rules alone catch little because the tenant rule set is empty, so only the built-in contact checks can fire." và "On this test set, tenant-specific rules have no effect; the small differences come from the built-in contact checks."
- Chương 5: "The evaluation shows how much each layer contributes; on the current test set the rules add little because no shop rules were set."

**Vì sao đây là vấn đề:** bốn điểm.
1. Tên dòng "Rules only" khiến người đọc hiểu là công năng rules của sản phẩm đã được đo. Thực tế **chưa có rule tenant nào được đặt** trong database dùng cho đánh giá. Chế độ "rules only" của script đánh giá chỉ bật tầng L1, trong đó có các contact check dựng sẵn (số điện thoại, URL, keyword) và danh sách rule rỗng. Vì vậy con số 3.5% và 0.1% là của các contact check, **không phải** của rules layer do người dùng cấu hình.
2. Câu "tenant-specific rules have no effect on this test set" là kết luận quá mức. Không có rule nào được đặt thì không thể nói rules "không có tác dụng"; chỉ có thể nói "chưa đo được tác dụng của rule tenant".
3. Chương 5 viết "evaluation shows how much each layer contributes", nhưng thực tế mới đo được đóng góp của model và contact check dựng sẵn. Các tầng memory, duplicate, burst, override, cache không chạy (xem A2), rule tenant chưa có.
4. Về mặt logic, "rules only" có precision 0.0% là bình thường: contact check chỉ tạo review signal (severity APPROVE/evidence, không tự tạo hide decision), nên không có auto-hide nào đúng. Người đọc dễ hiểu nhầm là rules layer hỏng.

**Nguồn hiện có:** mục 6 "Ablation (Vietnamese, real rows)" của báo cáo đánh giá ngày 18/12/2026 (`reports/eval_2026-12-18.md`) chứa đúng bảng rules only / model only / rules + model. Đây là kết quả chạy thật của script `backend/scripts/eval_offline.py`; không phải số bịa. Vấn đề nằm ở cách đặt tên và diễn giải, cộng với việc thiếu rule tenant.

**Ghi chú kỹ thuật quan trọng:** script `eval_offline.py` chạy **không kết nối database** ("No DB: L0 + L1 rules with an empty tenant rule set + model + decide()"). Do đó, chỉ đẩy rule vào database bằng script mới **không** làm thay đổi kết quả đánh giá offline. Muốn đo rules layer phải sửa `eval_offline.py` để đọc bộ rule từ CSV hoặc từ database của tenant, rồi chạy lại. Đây là một việc phát triển thêm, không chỉ là cấu hình.

**Các lựa chọn:**
- **A1-1. Chỉ sửa chữ (không chạy lại).** Đổi tên dòng thành "Built-in contact checks only (no tenant rules)"; sửa câu sau bảng thành "the tenant rule set was empty, so this setup measures only the built-in contact checks; the tenant rules layer was not measured"; sửa Chương 5 mục 5.1.2 và thêm một câu vào 5.2.2 (limitations). Nhanh, trung thực, không cần chạy gì; nhược điểm là báo cáo không có số liệu cho rules layer do người dùng cấu hình.
- **A1-2. Chạy thí nghiệm bổ sung có rule.** Tự định nghĩa bộ rule mẫu (ví dụ blacklist vài cụm từ spam, whitelist số điện thoại/domain của shop), đẩy vào DB bằng `backend/scripts/push_rules.py` (xem Phụ lục B), sửa `eval_offline.py` để dùng bộ rule đó, rồi chạy lại. Cần ghi rõ bộ rule là do tác giả tự soạn để minh họa, không phải rule của shop thật; kết quả phụ thuộc vào bộ rule; nếu blacklist có action hide thì pipeline dừng sớm và nhiều chỉ số thay đổi, kéo theo phải rà lại toàn bộ Chương 4 và Chương 5 để giữ nhất quán.
- **A1-3. Làm cả hai (khuyến nghị nếu còn thời gian).** Giữ Bảng 4.4 cho phần contact check dựng sẵn (đổi tên cho đúng) và thêm một bảng hoặc một đoạn riêng cho kịch bản có bộ rule mẫu. Như vậy tách rõ hai thứ: cái đã đo và cái chưa đo.

**Khuyến nghị:** chọn A1-3 nếu bạn có thời gian sửa `eval_offline.py` và chạy lại; nếu không, chọn A1-1. Không nên giữ nguyên cách viết hiện tại.

**Cần gì:** quyết định phương án; nếu chọn A1-2/A1-3 thì cần bộ rule cuối cùng (file CSV bạn tự sửa) và một lần chạy đánh giá lại.

### A2. Các tầng L1.5 chưa chạy và tên "full pipeline" chưa đúng

**Vị trí:** mục 4.2.1 (câu duplicate và burst layer không chạy), 4.2.4 (đoạn layer attribution), Bảng 4.4 dòng "Rules and model (full pipeline)", Chương 5 mục 5.1.2 ý 2 và 5.2.2.

**Báo cáo đang viết gì:** test export không có thông tin tác giả nên tầng near-duplicate và burst không chạy; không có override và cache vì đánh giá offline không có lịch sử. Mục 4.2.4 ghi "only 14 items (0.3%) were resolved before the model, by the empty-text check, and 4,874 reached the model". Dòng thứ ba của Bảng 4.4 tên là "Rules and model (full pipeline)".

**Vì sao đây là vấn đề:**
1. "Rules and model (full pipeline)" thực chất chỉ chạy normalise, rules và model. Gọi là "full pipeline" dễ hiểu nhầm là toàn bộ bốn tầng đã chạy.
2. Chương 5 nói đánh giá cho thấy "how much each layer contributes", trong khi các tầng memory, duplicate, burst không được đo; phần thoát trước model chỉ có 14 mục nhờ empty text.
3. Con số 0.3% thoát trước model không đại diện cho hệ thống thật, vì hệ thống thật có override, cache, near-duplicate và burst.

**Các lựa chọn:**
- **A2-1. Sửa chữ (khuyến nghị).** Đổi tên dòng thành "Rules and model"; thêm một câu ngay sau bảng: "The memory, duplicate and burst layers did not run on this test set, because the test rows have no author and no prior history." Bổ sung câu tương ứng vào 5.2.2 (mục 5.2.2 đã có câu "does not run the duplicate, burst, override and cache layers"). Sửa câu Chương 5 5.1.2 cho đúng: đánh giá đo đóng góp của model và contact check, chưa đo các tầng L1.5.
- **A2-2. Đo bổ sung.** Cần tạo bộ dữ liệu có cột tác giả và một lượt chạy lại, tốn công và có thể phải sửa script đánh giá. Chỉ nên chọn nếu bạn có nhiều thời gian.

**Khuyến nghị:** A2-1. Đây là lỗi cách gọi tên, sửa không ảnh hưởng số liệu.

**Cần gì:** quyết định A2-1 (tôi sẽ sửa các câu ở 4.2.5, 4.2.4, 5.1.2 và 5.2.2).

### A3. Đánh giá chính dùng policy mặc định, không phải policy production

**Vị trí:** mục 4.2.1 (đoạn policy), mục 4.2.4 (Bảng 4.3), Chương 5 mục 5.2.2.

**Báo cáo đang viết gì:** đánh giá chính chạy với policy mặc định 0.60 cho review và 0.95 cho hide ở cả hai nhãn. Tenant mới nhận ngưỡng đã hiệu chuẩn: toxic 0.68 review / 0.91 hide, spam 0.50 review / 0.83 hide. Báo cáo đã có câu cảnh báo: "These thresholds differ from the calibrated thresholds that new tenants receive (Section 4.1.1), so the rates below describe the default policy, not the production setting."

**Vì sao đây là vấn đề:** các số headline (2,078 approve, 1,358 review, 1,452 hide, review rate 57.5%, auto-hide precision 99.3% và 99.4%) đều ở policy mặc định. Báo cáo chưa có kết quả hệ thống ở policy mà tenant thật dùng. Hội đồng có thể hỏi "hệ thống thật cho kết quả gì?". Không được tự suy đoán là review rate thấp hơn hay cao hơn. Riêng phần an toàn (mục 4.2.2) đã có số cho cả hai policy.

**Nguồn hiện có:** ngưỡng production lấy từ metadata model; script `eval_offline.py` có tham số `--policy` nhận `default` hoặc đường dẫn file JSON, nên về kỹ thuật có thể chạy lại với policy production.

**Các lựa chọn:**
- **A3-1. Giữ nguyên số và ghi rõ limitation (khuyến nghị nếu không kịp chạy).** Mục 5.2.2 thêm câu: "System-level detection rates under the production calibrated thresholds were not measured on the main test set." Cách này trung thực và không phải chạy lại.
- **A3-2. Chạy đánh giá bổ sung ở policy production.** Cần tạo file JSON policy production đúng định dạng script mong đợi, chạy lại, thêm bảng hoặc đoạn ngắn (ví dụ trong 4.2.4). Lưu ý phải giữ số chính nhất quán: hoặc giữ số default làm headline và thêm số production, hoặc đổi headline sang production thì phải cập nhật toàn bộ Chương 4, 5 và tóm tắt.

**Khuyến nghị:** A3-1 nếu bạn còn ít thời gian; A3-2 nếu bạn định chạy lại đánh giá (ví dụ làm luôn cùng A1).

**Cần gì:** quyết định phương án.

### A4. Low-rating guard không được chạy trong đánh giá chính

**Vị trí:** mục 4.2.2 (câu test export không có cột rating), mục 3.3.3 và 3.3.4 (thiết kế guard), Chương 5 mục 5.2.2.

**Báo cáo đang viết gì:** guard bảo vệ review chấm điểm thấp nhưng hợp lệ khỏi bị tự động ẩn; nó chỉ chạy khi có rating. Test export chính không có cột rating, nên guard không hoạt động ở đó; khoảng 3/60 và 0/60 ca bị review trong bộ an toàn là kết quả ở bộ 300 dòng riêng (mục 4.2.2).

**Vì sao đây là vấn đề:** một tính năng được nêu là điểm mạnh (FR-10, NFR "fair moderation") nhưng chưa có phép đo trực tiếp nào trên bộ đánh giá chính cho thấy guard thực sự bắt được trường hợp nào. Cần nói rõ điều này để tránh bị xem là claim quá mức.

**Các lựa chọn:**
- **A4-1. Ghi limitation và mô tả đúng (khuyến nghị).** Thêm vào 5.2.2: "The main test export has no rating column, so the low-rating guard was not exercised in the main evaluation."
- **A4-2. Đo bổ sung** nếu file đánh giá an toàn (`reports/safety_gold_v2_2026-12-19_cases.csv`) có cột rating: chạy một phép kiểm nhỏ và báo cáo. Nếu không có cột rating thì không làm được.

**Khuyến nghị:** A4-1.

**Cần gì:** quyết định phương án; bạn kiểm tra giúp file safety có cột rating hay không (tôi có thể kiểm tra nếu bạn muốn).

### A5. Split identifier dùng chung, chưa loại trừ rò rỉ

**Vị trí:** Data warning 1 ở mục 4.2.1; Chương 5 mục 5.2.2 và 5.3.1 ý 2; `reports/LIMITATIONS.md`.

**Báo cáo đang viết gì:** file test và model mang cùng một split identifier (`v2-unified-balanced-seed42`). Guard của script đã chặn lần chạy đầu; báo cáo được tạo với cờ override có in cảnh báo. Manifest cho thấy không có trùng văn bản và không có trùng nhóm giữa train/val/test, nhưng vì cùng identifier nên không thể loại trừ rò rỉ. Đánh giá lại trên split độc lập là việc còn lại.

**Vì sao đây là vấn đề:** đây là rủi ro về tính khoa học của toàn bộ số liệu. Báo cáo đã nêu trong Data warning 1 và limitation, nên ở mức hiện tại là chấp nhận được về mặt minh bạch. Nếu hội đồng yêu cầu số chắc chắn hơn thì phải làm split mới.

**Các lựa chọn:**
- **A5-1. Giữ disclosure hiện tại (khuyến nghị).** Đã có Data warning 1, 5.2.2 và 5.3.1.
- **A5-2. Làm split độc lập và đánh giá lại.** Tốn công lớn (tạo split mới từ cùng pipeline, chạy eval, cập nhật toàn bộ số trong Chương 4 và 5). Chỉ nên chọn nếu còn nhiều thời gian.

**Khuyến nghị:** A5-1.

**Cần gì:** quyết định phương án.

---

## 2. Nhóm B — Điều kiện đo chưa đủ hoặc thiếu số đo

### B1. NFR-7 (false-hide trên bình luận hợp lệ) chưa khẳng định được ngưỡng ≤ 1%

**Vị trí:** bảng 2.12 (NFR-7), mục 4.2.2, Chương 5 mục 5.2.2.

**Báo cáo đang viết gì:** bộ an toàn 300 dòng, có 60 ca bình luận hợp lệ mỗi ngôn ngữ. Ở ngưỡng production: tiếng Việt 0/60 false hide (0.0%; khoảng tin cậy 95% Wilson 0.0–6.0%) và 3/60 false review (5.0%); tiếng Anh 1/60 false hide (1.7%; CI 0.3–8.9%) và 0/60 false review. Ở policy mặc định: cả hai ngôn ngữ 0/60 false hide, 2/60 false review (3.3%).

**Vì sao đây là vấn đề:** 60 mẫu mỗi ngôn ngữ quá ít để khẳng định tỉ lệ dưới 1%; cận trên khoảng tin cậy là 6.0% (vi) và 8.9% (en). Báo cáo đã nói rõ NFR-7 "not yet statistically confirmed", nên đây là limitation đã công khai. Bộ này cũng lấy lại các dòng held-out của cùng bản dữ liệu chứ không phải split độc lập.

**Các lựa chọn:**
- **B1-1. Giữ limitation (khuyến nghị).**
- **B1-2. Tăng số mẫu** (ví dụ 200–300 ca mỗi ngôn ngữ) và chạy lại, nếu bạn tự tạo thêm được dữ liệu có nhãn. Việc này phụ thuộc dữ liệu, không chỉ là chạy script.

**Khuyến nghị:** B1-1.

### B2. NFR-4 (CPU fallback) không có số đo

**Vị trí:** bảng 2.12 (NFR-4: "At least 5 events per second; measured value is reported"); Chương 4 chỉ nhắc "The CPU fallback and the single-machine deployment need no cloud service" ở mục 4.3.3, không có số; Chương 5 không có số.

**Vì sao đây là vấn đề:** yêu cầu ghi "measured value is reported" nhưng báo cáo không báo cáo giá trị nào. Hội đồng đối chiếu bảng yêu cầu với Chương 4 sẽ thấy thiếu.

**Các lựa chọn:**
- **B2-1. Đo throughput CPU** bằng worker chạy không GPU (có thể lấy từ benchmark hoặc một lần chạy riêng). Cần thời gian chạy và chốt cấu hình.
- **B2-2. Ghi limitation** rằng CPU fallback được hỗ trợ nhưng không đo throughput, nếu không kịp. Khi đó bảng 2.12 nên được hiểu là mục tiêu, và Chương 5 nêu rõ.

**Khuyến nghị:** B2-1 nếu bạn có ~1–2 giờ chạy thử; nếu không B2-2.

### B3. Backlog mặc định 200 trượt mục tiêu latency; chưa đếm phần giải thích bị thiếu

**Vị trí:** mục 4.2.8, Data warning 2 (mục 4.2.8), Chương 5 mục 5.2.3.

**Báo cáo đang viết gì:** load test đạt mục tiêu 3,000 ms ở 20, 50 và 100 request/s khi đặt explanation backlog limit = 50 (p95 end-to-end 1,654.7 ms; 1,948.6 ms; 1,367.0 ms). Với giới hạn mặc định 200 thì không đạt ở 50 và 100 request/s. Báo cáo không trích số đo của lần 200; báo cáo load test cũ ngày 18/12 có p95 7,144.8 ms ở 50 request/s và 5,917.1 ms ở 100 request/s (20 request/s là 1,788.0 ms). Khi tải cao, một số item không có word-occlusion explanation, quyết định không đổi; nhưng chưa có con số bao nhiêu item bị thiếu giải thích.

**Vì sao đây là vấn đề:** mục tiêu NFR-2 chỉ đạt khi đổi cấu hình khỏi mặc định; cần nói rõ (báo cáo đã có). Phần "explanation coverage" là một tác dụng phụ của giới hạn 50 chưa được định lượng; nếu có số sẽ thuyết phục hơn khi bảo vệ.

**Các lựa chọn:**
- **B3-1. Giữ disclosure hiện tại (khuyến nghị).** Có thể thêm số của lần chạy mặc định 200 vào Data warning 2 để cụ thể hơn (không cần chạy lại, chỉ trích báo cáo 18/12).
- **B3-2. Đo số item thiếu explanation khi tải cao** bằng cách đếm trong lần load test hoặc từ DB sau khi chạy; cần chạy lại load test.

**Khuyến nghị:** B3-1, thêm số đo mặc định 200 vào warning nếu bạn đồng ý.

### B4. So sánh 4 model chỉ có 1 lần chạy, 1 seed

**Vị trí:** mục 4.3.1 (đoạn macro F1 0.9517 so với 0.9421, chênh 0.0096), Chương 5.

**Báo cáo đang viết gì:** InfoXLM-base đầu bảng, hơn model thứ hai 0.0096 macro F1 trên bộ test cân bằng. Báo cáo đã nói rõ "rests on one run per model with one seed, so the gap does not support a firm conclusion; three to five runs per model or a bootstrap interval on the test set would be needed".

**Vì sao đây là vấn đề:** chênh lệch nhỏ có thể là dao động giữa các seed; đã được ghi limitation nên chấp nhận được. Muốn chắc phải chạy nhiều seed (rất tốn thời gian GPU) hoặc bootstrap interval trên test set (về lý thuyết làm được từ xác suất đã lưu, nhưng chưa có trong repo).

**Các lựa chọn:** B4-1 giữ disclosure (khuyến nghị); B4-2 chạy thêm seed nếu còn thời gian.

### B5. Thời gian tiết kiệm dựa trên giả định 10 giây/item

**Vị trí:** mục 4.3.2, Chương 5 mục 5.2.4.

**Báo cáo đang viết gì:** giả định 10 giây công người cho mỗi item. Với 4,888 item, đọc tay hết mất khoảng 13.6 giờ. Hệ thống tự approve 2,078 và hide 1,452 item (3,530 item), tiết kiệm 35,300 giây, khoảng 9.8 giờ, tức 72.2%. Còn 1,358 item vào review queue, chiếm 27.8%. Báo cáo đã ghi rõ đây là giả định, không phải đo thời gian thật.

**Vì sao đây là vấn đề:** con số 72.2% nghe hấp dẫn nhưng phụ thuộc hoàn toàn vào giả định và giả định moderator đọc hết mọi item. Đã có disclosure; nếu muốn số thật cần đo với moderator (thuộc phạm vi A4/C2).

**Lựa chọn:** B5-1 giữ disclosure (khuyến nghị); B5-2 đo thời gian thật nếu có người dùng thử.

### B6. Chi phí hosting/1.000 event chưa tính

**Vị trí:** mục 4.3.3 (placeholder `[TO BE ADDED: hosting cost per 1,000 events...]`), Chương 5 mục 5.3.2 ý 4.

**Báo cáo đang viết gì:** ở 100 request/s worker duy trì 90.6 event/s, khoảng 326,000 event/giờ. Chi phí hosting mỗi event = giá hosting mỗi giờ chia cho khoảng 326,000. Chưa có giá hosting thật nên ô này còn trống.

**Vì sao đây là vấn đề:** là một placeholder; nếu không điền thì báo cáo không nêu được chi phí thật, và phần kinh doanh chỉ dừng ở giả định.

**Lựa chọn:** B6-1 điền khi bạn chốt giá hosting (ví dụ giá thuê GPU/cloud theo giờ hoặc giá điện + máy); B6-2 giữ placeholder và ghi rõ trong limitation/hướng phát triển (Chương 5 đã có ý 4 ở 5.3.2).

**Khuyến nghị:** B6-2 nếu không có bảng giá thật; nếu có, tôi tính giúp từ giá giờ.

---

## 3. Nhóm C — Dữ liệu và bằng chứng cần bổ sung

### C1. Chưa kiểm nhãn tay 100 ca lỗi

**Vị trí:** mục 4.2.6 và placeholder `[TO BE ADDED: manual label check...]`.

**Hiện trạng:** đã lưu 100 ca lỗi gồm 30 toxic false negative, 28 toxic false positive, 30 spam false negative và 12 spam false positive. Báo cáo đã nêu ba xu hướng từ tên nguồn và điểm số, nhưng chưa có người xác nhận nhãn đúng/sai của từng ca.

**Vì sao đáng quan tâm:** đây là bằng chứng định tính cho phần error analysis; kiểm tay giúp biết lỗi do model hay do nhãn nguồn sai.

**Lựa chọn:** C1-1 bạn kiểm (có thể lọc trước các ca đáng ngờ để giảm công); C1-2 giữ placeholder và nói rõ trong limitation/hướng phát triển (Chương 5 mục 5.3.1 ý 4).

---

### C2. Chưa có pilot/user feedback; 4 giả thuyết chưa kiểm

**Vị trí:** mục 4.2.10 (placeholder pilot results), Bảng 4.8 (4 giả thuyết Lean Startup), Chương 5 mục 5.2.4.

**Hiện trạng:** báo cáo nói rõ chưa có người dùng thử thật. Kế hoạch pilot: mời 20–30 sinh viên dùng dashboard và demo store trong một tuần, khảo sát 5 mức độ, đọc số appeal/restore. Cả bốn giả thuyết ở Bảng 4.8 đều chưa kiểm.

**Vì sao đáng quan tâm:** các giả thuyết thương mại (đặc biệt giả thuyết "false-hide ≤ 1% với khoảng tin cậy hẹp" và "có store trả tiền") sẽ bị hỏi khi bảo vệ. Đã có disclosure nên chấp nhận được nếu không kịp.

**Lựa chọn:** C2-1 chạy pilot nếu còn thời gian (tốn vài ngày và cần người tham gia); C2-2 giữ nguyên và ghi limitation (khuyến nghị).

---

### C3. Chưa có case study audit trên shop thật (tùy chọn)

**Vị trí:** placeholder ở mục 4.1.2 (`[TO BE ADDED: real-shop case study in audit mode...]; optional`).

**Hiện trạng:** báo cáo ghi rõ là tùy chọn và có thể dùng demo store nếu không có dữ liệu shop thật.

**Lựa chọn:** C3-1 xóa placeholder và dùng demo store (khuyến nghị nếu không có shop thật); C3-2 bổ sung nếu bạn có bộ comment xuất từ một shop (không nên đưa dữ liệu cá nhân).

---

### C4. Chưa có ảnh chụp màn hình

**Vị trí:** Hình 3.10–3.12 ở mục 3.4.2 (placeholder trong Chương 3 và danh mục hình ở `00_title_and_toc.md`); bằng chứng demo ở mục 4.1.2 (storefront trước/sau khi ẩn, Review queue, detail drawer, Overview, Playground, Audit).

**Hiện trạng:** Bảng 4.1 mô tả các phản ứng kỳ vọng của hệ thống trên demo store, nhưng chưa có ảnh/bản chụp nào trong báo cáo để chứng minh.

**Lựa chọn:** C4-1 bạn chụp khi app đang chạy; C4-2 nếu không kịp, giữ placeholder và nói rõ bằng chứng trực quan chưa có (không nên để câu ở 4.1.2 đọc như đã chứng minh xong).

---

### C5. Chưa có kết quả UX test/bình luận người dùng

**Vị trí:** placeholder ở mục 3.4.3 (`[TO BE ADDED: UX test results or user comments...]`).

**Lựa chọn:** C5-1 xóa placeholder nếu không làm UX test; C5-2 bổ sung nếu có phỏng vấn thử (cũng thỏa một phần C2).

---

### C6. Chi tiết môi trường deployment nếu khác máy đánh giá

**Vị trí:** placeholder ở mục 3.1.5 (`[TO BE ADDED: deployment environment details if they differ from the evaluation machine...]`).

**Hiện trạng:** Chương 4 mô tả máy đánh giá và môi trường deploy đã kiểm ngày 18/12/2026 (RTX 3050 Ti, PyTorch 2.15.0, CUDA 13.2, Python 3.12.3, Linux x86-64). Nếu deployment bạn dùng chỉ là máy này thì không cần thêm gì.

**Lựa chọn:** C6-1 xác nhận trùng máy và xóa placeholder; C6-2 điền khác biệt nếu có.

---

### C7. Phần bìa/TOC còn placeholder

**Vị trí:** `00_title_and_toc.md`: nhận xét của GVHD (dòng 31), lời cảm ơn có chú thích sửa thông tin cá nhân (dòng 45), số trang (dòng 51), Appendices (dòng 90), danh mục hình 3.10–3.12 (dòng 181–183).

**Lựa chọn:** điền trước khi nộp; các mục này không ảnh hưởng số liệu.

---

## 4. Phụ lục A — 17 chỗ `[TO BE ADDED]` trong bản nháp

| # | File | Vị trí | Nội dung cần điền |
|---:|---|---|---|
| 1 | `00_title_and_toc.md` | Nhận xét GVHD | Ý kiến của giảng viên |
| 2 | `00_title_and_toc.md` | Lời cảm ơn | Sửa thông tin cá nhân trước khi nộp |
| 3 | `00_title_and_toc.md` | Danh mục | Số trang (tạo từ bản Word cuối) |
| 4 | `00_title_and_toc.md` | Mục lục | Appendices |
| 5–7 | `00_title_and_toc.md` | Danh mục hình | Hình 3.10, 3.11, 3.12 (chụp màn hình) |
| 8 | `03_product_design.md` | 3.1.5 | Chi tiết môi trường deploy nếu khác máy đánh giá |
| 9–11 | `03_product_design.md` | 3.4.2 | Hình 3.10–3.12: ảnh chụp Overview, Review queue + drawer, Playground |
| 12 | `03_product_design.md` | 3.4.3 | Kết quả UX test hoặc bình luận người dùng |
| 13 | `04_deployment_business.md` | 4.1.2 | Ảnh bằng chứng demo (storefront trước/sau, Review queue, drawer, Overview, Playground, Audit) |
| 14 | `04_deployment_business.md` | 4.1.2 | Case study audit shop thật (tùy chọn) |
| 15 | `04_deployment_business.md` | 4.2.6 | Kiểm nhãn tay 100 ca lỗi |
| 16 | `04_deployment_business.md` | 4.2.10 | Kết quả pilot |
| 17 | `04_deployment_business.md` | 4.3.3 | Chi phí hosting/1.000 event |

Ngoài ra 5 chương đều có câu mở đầu "Missing items are marked `[TO BE ADDED]`"; khi xóa hết placeholder thì nên xóa hoặc sửa các câu này.

---

## 5. Phụ lục B — Script đẩy rules vào database

Đã tạo:
- Script: `backend/scripts/push_rules.py`
- File CSV để bạn sửa: `backend/data/rules.csv` (chỉ có dòng tiêu đề, bạn thêm dòng)
- File CSV ví dụ: `backend/data/rules.example.csv` (6 dòng mẫu, tất cả `enabled=false` để chạy thử không bật rule nào)

Cách chạy (đứng ở thư mục `backend/`):

```
python scripts/push_rules.py --csv data/rules.csv --tenant demo --dry-run
python scripts/push_rules.py --csv data/rules.csv --tenant demo
```

Nếu chưa kích hoạt môi trường ảo (venv), dùng `backend/.venv/bin/python` thay cho `python`. Cần database đang chạy (`docker compose ps` thấy service `db`). Nên chạy `--dry-run` trước để xem danh sách rule sẽ thêm.

Quy tắc cho file CSV:
- Cột: `kind,pattern,is_regex,action,label,enabled`.
- `kind`: `blacklist`, `whitelist_phone`, `whitelist_domain` hoặc `whitelist_phrase`.
- `pattern`: tối đa 500 ký tự; nếu regex thì tối đa 200 ký tự, không lồng quantifier như `(a+)+`.
- **Cách viết pattern cho `blacklist`:** pattern có dấu được so khớp nguyên dấu, nguyên từ/cụm từ (ví dụ `cặc` chỉ khớp `cặc`, không khớp `các`); pattern không dấu được so khớp nguyên từ/cụm từ trên văn bản đã bỏ dấu nên bắt được cả biến thể có dấu, không dấu và teencode (ví dụ `cac` khớp `cặc`, `các`, `cac`). Chữ hoa/thường không quan trọng. Regex chạy trên cả văn bản đã bỏ dấu lẫn văn bản giữ dấu. `whitelist_phrase` viết có dấu hay không dấu đều được (so khớp nguyên cụm trên văn bản đã bỏ dấu). `whitelist_domain` viết chữ thường; `whitelist_phone` ghi dãy số (ví dụ `0905123456`).
- `blacklist`: phải có `action` (`review` hoặc `hide`) và `label` (`toxic` hoặc `spam`).
- Whitelist: để trống `action` và `label`, `is_regex=false`.
- Dòng bắt đầu bằng `#` và dòng trống được bỏ qua.
- Chạy lại nhiều lần không tạo trùng: rule cùng `kind` + `pattern` + `is_regex` sẽ được bỏ qua nếu giống hệt, hoặc báo xung đột nếu khác `action`/`label`/`enabled` (script không tự sửa rule cũ).
- Mỗi rule thêm mới có một dòng audit log (`rule.create`).

Lưu ý: script này chỉ đẩy rule vào DB cho hệ thống chạy thật (worker/API/UI). Nó **không** làm thay đổi kết quả `eval_offline.py` vì script đánh giá chạy độc lập không dùng DB (xem A1).

---

## 6. Mẫu trả lời quyết định

Bạn trả lời theo mã, ví dụ:
- A1: chọn 1 / 2 / 3 (hoặc ghi rõ)
- A2: chọn 1 hay 2
- A3: chọn 1 hay 2
- A4: chọn 1 hay 2
- A5: chọn 1 hay 2
- B1–B6: giữ nguyên hay làm bổ sung (mục nào)
- C1–C7: giữ nguyên, xóa placeholder hay bổ sung

Sau khi bạn chốt hết, tôi sẽ sửa báo cáo theo đúng quyết định và chạy kiểm tra lại. Tôi chưa sửa gì trong lúc chờ.
