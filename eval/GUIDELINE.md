# Hướng dẫn viết câu hỏi `dev` / `held-out` (M1)

Áp dụng cho bộ tài liệu M1: Bộ luật Lao động 2019 (`45/2019/QH14`) và Luật Bảo hiểm xã hội 2024 (`41/2024/QH15`). Quy trình gốc: [docs/03 §3](../docs/03-EVALUATION-AND-BENCHMARKS.md#3-quy-trình-tạo-bộ-câu-hỏi).

## 1. Nguyên tắc

- Câu hỏi do **người** viết tay, đọc văn bản trước. Câu do model sinh **không** vào `dev` hay `held-out`.
- Viết như người dùng thật hỏi: tự nhiên, không chép nguyên văn điều luật, không nhắc "Điều N" trừ loại `rare_keyword`.
- Một câu chỉ hỏi một ý, trừ loại `multi_chunk`.
- `dev` và `held-out` viết riêng, không dùng chung đoạn bằng chứng nếu tránh được.

## 2. Mỗi câu gồm

Theo `src/docu/eval/dataset.py`: `id`, `text`, `ground_truth`, `category`, `gold_pages`, `gold_spans`, `author_date`, `split`.

- `ground_truth`: câu trả lời đúng, ngắn, nêu rõ điều/khoản.
- `gold_spans`: đoạn văn **nguyên văn** chứa đáp án (đủ dài để định danh, khớp không phân biệt hoa thường). Đo theo span, không theo id đoạn.
- `gold_pages`: trang PDF vật lý chứa span (phụ trợ).
- Câu `out_of_scope`: `gold_spans` và `gold_pages` rỗng.

## 3. Nhãn loại

| `category` | Loại ở docs/03 | Ví dụ |
|---|---|---|
| `fact` | tra cứu một chi tiết | Thời gian thử việc tối đa với công việc cần trình độ đại học? |
| `reasoning` | nhiều bước | Tính số ngày nghỉ phép khi làm 8 tháng trong năm? |
| `multi_chunk` | tổng hợp | So điều kiện nghỉ thai sản giữa hai luật |
| `rare_keyword` | từ khóa hiếm, số hiệu, tên riêng | Điều khoản về "lao động cao tuổi" |
| `out_of_scope` | không có đáp án trong kho | Mức thuế thu nhập cá nhân? (≥ 15% tổng số) |

Loại "bảng/số liệu" và "hình" của docs/03 gộp vào `fact`/`rare_keyword` ở bộ này vì văn bản luật gần như không có bảng hay hình; ghi rõ khi báo cáo.

## 4. Số lượng

- `dev`: 100–200 câu; mỗi loại ≥ 15 câu (trừ loại kho không có); `out_of_scope` ≥ 15%.
- Gắn nhãn hai lần cho ≥ 20% số câu, đo Cohen's κ, người thứ ba phân xử.

## 5. Không commit

Văn bản luật **không** commit (câu hỏi `dev` do người viết cũng lưu ngoài repo); repo chỉ lưu id, SHA-256 và số hiệu (AGENTS.md). Câu `dev` lưu ngoài repo (ví dụ `~/m1-questions.jsonl`).

## 6. Bộ `smoke` do model soạn (`2026-12-20`)

[`eval/smoke/questions.jsonl`](./smoke/questions.jsonl): 112 câu do subagent soạn từ hai luật theo hướng dẫn trên, gắn `"set": "smoke"` và `"doc"` (file nguồn). Trường `split` là `dev` **chỉ để harness nạp được**; đây **không** phải `dev` thật. `gold_spans` khớp nguyên văn với văn bản trang (đã kiểm bằng script, gộp khoảng trắng, NFC); `gold_pages` là số trang PDF. Số đo trên bộ này ghi vào Ledger kèm chú thích "câu do model soạn" (xem [LESSONS §2](../LESSONS.md)). Chưa có `held-out`.
