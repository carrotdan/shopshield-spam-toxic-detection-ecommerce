# START HERE (tiếng Việt) — cách giao bộ spec này cho AI agent

## Cấu trúc
```
shopshield-specs/
  AGENTS.md              ← agent luôn đọc đầu tiên (quy tắc làm việc + cấm kỵ)
  docs/01..11            ← spec chi tiết; agent chỉ đọc file mà milestone yêu cầu
  START_HERE_vi.md       ← file này, dành cho bạn
```
Cách dùng: tạo thư mục dự án mới, copy `AGENTS.md` ra gốc và thư mục `docs/` vào dự án (agent cần đọc được).

## Prompt khởi động (dán cho agent, mỗi milestone một lần)
```
Read AGENTS.md first. Then read docs/10_MILESTONES.md and execute ONLY milestone M0.
Read only the docs that the milestone lists. Follow the hard rules in AGENTS.md.
When finished, stop and reply with the Milestone report template. Do not start the next milestone.
```
Sang milestone sau: đổi `M0` thành `M1`, `M2`... Nếu agent mất ngữ cảnh, dán lại prompt này; mọi trạng thái nằm trong repo (code, `docs/DECISIONS.md`, `QUESTIONS.md`).

## Sau mỗi milestone, bạn kiểm tra
1. Chạy đúng các lệnh ở mục **Accept** của milestone (đừng chỉ tin báo cáo của agent).
2. Đọc `QUESTIONS.md` và `docs/DECISIONS.md` xem agent đã tự quyết điều gì.
3. Với M2 trở đi: chạy thử worker + `simulate.py` và nhìn bảng `decisions`.

## Những thứ bạn phải cung cấp (và khi nào)
| Khi nào | Cần gì |
|---|---|
| M2 | `data/demo_stream.csv` (lấy từ **test split**, cột `text,rating`) để chạy mô phỏng |
| **M3** | chạy `step10_export_for_serving.py` ở cuối notebook hiện tại → tải `export_current.zip`, giải nén vào `models/current/` (gồm model, `model_meta.json`, `val_logits.npz`, `test_v1.csv`, file parity). Bản dưới đây là mô tả cũ: thư mục model `models/current/` (xem `docs/04` §Training-notebook handoff), `val_logits.npz`, `data/test.csv`, `data/val.csv`, `data/robust_test.csv`. **Gửi notebook train cho tôi trước khi train**, tôi sẽ chỉnh để xuất đúng định dạng này |
| M4 | tạo REST key trong WooCommerce (hướng dẫn click trong `infra/woo-demo/README.md`) |
| M9 | test vàng nếu đã gán xong (các dòng `quality=gold`) |

## Nếu trễ tiến độ
Cắt theo thứ tự **M10 → M8 → M7 → M6**. Không bao giờ cắt M0–M5 và phần đánh giá (M3 eval + M9), vì đó là bằng chứng cho đề tài.

## Lưu ý cho agent nhỏ (DeepSeek flash)
- Mỗi milestone chỉ cần đọc `AGENTS.md` + 1–3 file docs, nên ngữ cảnh nhỏ vẫn làm được.
- Nếu agent làm lệch spec, trỏ nó vào đúng mục (ví dụ "docs/03 §Decision algorithm") thay vì mô tả lại bằng lời.
- Nếu agent sinh quá nhiều test, nhắc quy tắc 4 trong `AGENTS.md`.
