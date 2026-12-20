# 01 — Product Requirements & Scope (`doc-understanding`)

- **Ngày lập:** `2026-12-20`
- **Trạng thái:** `M0 Draft` (chờ chủ repo trả lời câu hỏi mở ở [STATUS.md §3](../STATUS.md#3-câu-hỏi-mở-chặn-m1))
- **Repository:** `doc-understanding` (private; giấy phép chưa chốt)
- **Nguồn:** [R01](./research/01-RAG-VS-ALTERNATIVES.md) · [R02](./research/02-RAG-IMPROVEMENT-PAPERS.md) · [R03](./research/03-CPU-SUB-SECOND-ARCHITECTURE.md)

---

## 1. Bối cảnh & Bài toán

Cần một ứng dụng **tra cứu và hỏi đáp trên kho tài liệu** (chủ yếu PDF, có bản scan và bảng biểu, tiếng Việt là chính) chạy **trên CPU**, **phản hồi dưới 1 giây**, ở **quy mô lớn**.

Nghiên cứu ngày `2026-12-20` (R01) kết luận không có hướng nào "hiểu hơn RAG" sẵn sàng cho văn bản: world model (JEPA) chưa có cho tài liệu; GraphRAG chỉ lợi ở câu hỏi nhiều bước; ngữ cảnh dài và agent đọc nhiều vòng quá đắt cho đường hỏi dưới 1 giây trên CPU. Vì vậy nền tảng là **RAG lai cải tiến**, cộng các kỹ thuật dồn việc nặng về lúc nạp tài liệu (R03).

Repo tiền nhiệm [docs-qa](https://github.com/nkthienai-lucky/docs-qa) đã làm RAG có trích dẫn trên một tài liệu với PostgreSQL + pgvector và giao thức đánh giá đóng băng; dự án này khác ở ràng buộc **CPU, dưới 1 giây, quy mô lớn** và sẽ dùng lại bài học của `docs-qa` (xem [LESSONS.md §1](../LESSONS.md#1-pre-code-research)).

## 2. Người dùng (giả định, cần xác nhận)

| Người dùng | Nhu cầu |
|---|---|
| Người tra cứu | Hỏi một câu, thấy ngay đoạn tài liệu đúng kèm tên tài liệu và số trang để tự kiểm |
| Người cần câu trả lời tổng hợp | Câu trả lời viết lại có trích dẫn từng ý, chấp nhận chờ thêm khi câu cần tổng hợp |
| Người quản trị kho | Nạp, cập nhật, xóa tài liệu mà không làm chậm đường hỏi |

## 3. Goals & Non-Goals

### Goals
1. **Mốc A dưới 0,5 giây p95 trên CPU:** đoạn trích đúng nhất, tô đậm câu trả lời, kèm nguồn (tài liệu + trang), ở mọi mức quy mô đã chốt.
2. **Trích dẫn hoặc từ chối:** mọi câu trả lời LLM phải dẫn trang/đoạn; khi bằng chứng không đủ thì nói rõ là không tìm thấy, không đoán.
3. **Tiết kiệm CPU cho LLM:** bộ đệm, cặp hỏi đáp soạn sẵn và bộ định tuyến giảm số câu phải gọi LLM.
4. **Đo được, tái lập được:** mọi lựa chọn model và cấu hình được quyết định trên bộ đánh giá riêng tiếng Việt theo giao thức [docs/03](./03-EVALUATION-AND-BENCHMARKS.md).

### Non-Goals (ở giai đoạn đầu)
- **Không hứa câu trả lời LLM hoàn chỉnh (mốc C) dưới 1 giây** trên CPU, trừ khi lấy từ bộ đệm hoặc cặp soạn sẵn.
- **Không dựng GraphRAG / đồ thị tri thức** trước khi đánh giá cho thấy câu nhiều bước còn yếu.
- **Không fine-tune LLM** để nạp kiến thức tài liệu (kém hơn RAG cho dữ kiện mới, không trích dẫn được).
- **Không tìm theo ảnh trang** (ColPali/ColQwen/ColEmbed) trước khi bộ đánh giá cho thấy câu về biểu đồ sai nhiều.
- **Không có agent đọc nhiều vòng trên đường hỏi đồng bộ**; agent chỉ chạy lúc nạp tài liệu hoặc ở nhịp hai.
- **Không triển khai công khai** khi chưa có xác thực, giới hạn tần suất và quy tắc dữ liệu được chủ repo duyệt.

## 4. KPI định lượng

Ngưỡng dưới đây là **mục tiêu thiết kế**, không phải số đã đạt. Số thật ghi vào [STATUS.md §2](../STATUS.md#2-benchmark-ledger-verified-real-measurements).

| KPI | Mục tiêu | Ghi chú |
|---|---|---|
| p95 mốc A (máy chủ nhận câu → trả đoạn trích) | `< 500 ms` (mục tiêu `M1`: `< 400 ms` trên một máy) | Chưa gồm đường mạng |
| p95 mốc B (chữ đầu tiên của LLM) | `< 1 s` ở mức quy mô nhỏ | Mức vừa/lớn có thể cần GPU hoặc API, xem ADR-004 |
| Recall@20 trước xếp hạng lại | `TBD` sau baseline `M1` | Ngưỡng đặt sau khi có baseline, trước khi tinh chỉnh |
| Faithfulness câu trả lời | tham chiếu `> 0,8` (mốc của lộ trình LLM) | Không phải cam kết |
| Tỉ lệ từ chối đúng trên câu không có đáp án | `TBD` | Đo bằng Trust-Score hoặc tương đương |

## 5. Lộ trình Milestone (`M0–M5`)

| Milestone | Mục tiêu |
|---|---|
| **M0** | Tài liệu nền, ADR Proposed, docs gate CI. Chốt câu hỏi mở Q1–Q7. |
| **M1** | Bộ đánh giá 100–200 câu thật (`dev`/`held-out`) + phân tích PDF tiếng Việt + baseline mốc A trên một máy. |
| **M2** | Chọn reranker trên máy mục tiêu, LambdaMART lọc ứng viên. |
| **M3** | LLM stream sau mốc A, kiểm "ngữ cảnh đã đủ", trích dẫn bắt buộc. |
| **M4** | Bộ đệm, cặp hỏi đáp soạn sẵn, bộ định tuyến "có cần LLM". |
| **M5** | Kiểm tra tải và mở rộng ngang theo quy mô đã chốt; chạy `held-out` một lần. |

Chi tiết exit gate từng milestone: [STATUS.md §1](../STATUS.md#1-trạng-thái-milestone-m0m5).
