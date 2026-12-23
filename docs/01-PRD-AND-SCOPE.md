# 01 — Product Requirements & Scope (`doc-understanding`)

- **Ngày lập:** `2026-12-20` · **Sửa lần 1:** `2026-12-20` theo [báo cáo audit](./audits/2026-12-20-AUDIT-REPORT.md)
- **Trạng thái:** `M0 Draft` (chờ chủ repo trả lời câu hỏi mở ở [STATUS.md §3](../STATUS.md#3-câu-hỏi-mở-chặn-m1))
- **Repository:** `doc-understanding` (public từ `2026-12-20`; mã nguồn và tài liệu theo `MIT`, xem [LICENSE](../LICENSE))
- **Nguồn:** [R01](./research/01-RAG-VS-ALTERNATIVES.md) · [R02](./research/02-RAG-IMPROVEMENT-PAPERS.md) · [R03](./research/03-CPU-SUB-SECOND-ARCHITECTURE.md)

---

## 1. Bối cảnh & Bài toán

Cần một ứng dụng **tra cứu và hỏi đáp trên kho tài liệu** (chủ yếu PDF, có bản scan và bảng biểu, tiếng Việt là chính) chạy **trên CPU**, **phản hồi dưới 1 giây**, ở **quy mô lớn**.

Nghiên cứu ngày `2026-12-20` (R01) kết luận không có hướng nào "hiểu hơn RAG" sẵn sàng cho văn bản: world model (JEPA) chưa có cho tài liệu; GraphRAG chỉ lợi ở câu hỏi nhiều bước; ngữ cảnh dài và agent đọc nhiều vòng quá đắt cho đường hỏi dưới 1 giây trên CPU. Vì vậy nền tảng là **RAG lai cải tiến**, cộng các kỹ thuật dồn việc nặng về lúc nạp tài liệu (R03).

Repo tiền nhiệm [docs-qa](https://github.com/nkthienai-lucky/docs-qa) đã làm RAG có trích dẫn trên một tài liệu với PostgreSQL + pgvector và giao thức đánh giá đóng băng; dự án này khác ở ràng buộc **CPU, dưới 1 giây, quy mô lớn** và sẽ dùng lại bài học của `docs-qa` (xem [LESSONS.md §1](../LESSONS.md#1-pre-code-research)).

## 1b. Giả định quy mô (`2026-12-20`)

Chủ repo chưa có kho tài liệu; yêu cầu là **truy xuất cực nhanh và trả lời chuẩn xác**. Thiết kế theo hai mốc giả định, sẽ thay bằng số thật khi có kho:

| Mốc | Tài liệu | Đoạn | QPS cao điểm | Cam kết |
|---|---|---|---|---|
| Khởi đầu | ≤ 10 nghìn | ~500 nghìn | 5 | Mốc A p95 `< 0,5 s`, mốc B `< 1 s` |
| Mở rộng | 1 triệu | ~50 triệu | 50 | Mốc A p95 `< 0,5 s` |

Mức 10 triệu tài liệu / 500 QPS nằm ngoài phạm vi hiện tại.

## 2. Người dùng (giả định, cần xác nhận)

| Người dùng | Nhu cầu |
|---|---|
| Người tra cứu | Hỏi một câu, thấy ngay đoạn tài liệu đúng kèm tên tài liệu và số trang để tự kiểm |
| Người cần câu trả lời tổng hợp | Câu trả lời viết lại có trích dẫn từng ý, chấp nhận chờ thêm khi câu cần tổng hợp |
| Người quản trị kho | Nạp, cập nhật, xóa tài liệu mà không làm chậm đường hỏi |

## 3. Goals & Non-Goals

### Goals
1. **Mốc A dưới 0,5 giây p95 trên CPU:** đoạn trích đúng nhất, tô đậm câu trả lời, kèm nguồn (tài liệu + trang), hoặc "không tìm thấy" khi không đủ bằng chứng; mục tiêu cho mức quy mô đã chốt ở Q1–Q2 (mức lớn chưa có thiết kế đạt, xem docs/02 §1).
2. **Trích dẫn hoặc từ chối:** mọi câu trả lời LLM phải dẫn trang/đoạn; khi bằng chứng không đủ thì nói rõ là không tìm thấy, không đoán.
3. **Tiết kiệm CPU cho LLM:** bộ đệm, cặp hỏi đáp soạn sẵn và bộ định tuyến giảm số câu phải gọi LLM.
4. **Tôn trọng quyền truy cập:** lọc quyền ngay trong tìm kiếm (không lọc sau top-k); bộ đệm và ngân hàng câu hỏi theo khóa quyền và phiên bản kho, để không người dùng nào nhận câu trả lời trích tài liệu họ không được đọc (ADR-005, chờ Q8).
5. **Đo được, tái lập được:** mọi lựa chọn model và cấu hình được quyết định trên bộ đánh giá riêng tiếng Việt theo giao thức [docs/03](./03-EVALUATION-AND-BENCHMARKS.md).

### Non-Goals (ở giai đoạn đầu)
- **Không hứa câu trả lời LLM hoàn chỉnh (mốc C) dưới 1 giây** trên CPU, trừ khi lấy từ bộ đệm hoặc cặp soạn sẵn.
- **Không dựng GraphRAG / đồ thị tri thức** trước khi đánh giá cho thấy câu nhiều bước còn yếu.
- **Không fine-tune LLM để nạp kiến thức tài liệu** (kém hơn RAG cho dữ kiện mới, không trích dẫn được). Tinh chỉnh để dạy model bám nguồn, trích dẫn và từ chối (kiểu RAFT) được phép nếu qua cổng ở ADR-009.
- **Không tìm theo ảnh trang** (ColPali/ColQwen/ColEmbed) trước khi bộ đánh giá cho thấy câu về biểu đồ sai nhiều.
- **Không có agent đọc nhiều vòng trên đường hỏi đồng bộ**; agent chỉ chạy lúc nạp tài liệu hoặc ở nhịp hai.
- **Không triển khai công khai** khi chưa có xác thực, giới hạn tần suất và quy tắc dữ liệu được chủ repo duyệt.

## 4. KPI định lượng

Ngưỡng dưới đây là **mục tiêu thiết kế**, không phải số đã đạt. Số thật ghi vào [STATUS.md §2](../STATUS.md#2-benchmark-ledger-verified-real-measurements).

| KPI | Mục tiêu | Ghi chú |
|---|---|---|
| p95 mốc A (máy chủ nhận câu → trả đoạn trích) | `< 500 ms` (mục tiêu `M1`: `< 400 ms` trên một máy) | Chưa gồm đường mạng |
| p95 mốc B (token đầu tiên của LLM) | `< 1 s` ở mức quy mô nhỏ | Thiết kế không đặt bước kiểm "đủ bằng chứng" bằng LLM (0,5–2 s) trên đường tới mốc B (ADR-008); LLM đi qua API Gateway nội bộ, nên mốc B phụ thuộc gateway và phải đo ở `M3` (ADR-004) |
| Recall@20 trước xếp hạng lại | `TBD` sau baseline `M1` | Ngưỡng ghi ở [docs/03 §7](./03-EVALUATION-AND-BENCHMARKS.md#7-ngưỡng-chấp-nhận-điền-ở-cuối-m1-trước-vòng-tinh-chỉnh-đầu-tiên) trước khi tinh chỉnh |
| Faithfulness câu trả lời | tham chiếu `> 0,8` (mốc của lộ trình LLM) | Không phải cam kết |
| Tỉ lệ từ chối đúng trên câu không có đáp án | `TBD` | Đo bằng Trust-Score hoặc tương đương |

## 5. Lộ trình Milestone (`M0–M5`)

| Milestone | Mục tiêu |
|---|---|
| **M0** | Tài liệu nền, ADR Proposed, docs gate CI. Chốt câu hỏi mở Q1–Q7. |
| **M1** | Bộ đánh giá: `dev` 100–200 câu thật + `held-out` riêng + `train` (docs/03 §2) + phân tích PDF tiếng Việt + baseline mốc A trên một máy. |
| **M2** | Chọn reranker trên máy mục tiêu, LambdaMART lọc ứng viên. |
| **M3** | LLM stream sau mốc A, kiểm "ngữ cảnh đã đủ", trích dẫn bắt buộc. |
| **M4** | Bộ đệm, cặp hỏi đáp soạn sẵn, bộ định tuyến "có cần LLM". |
| **M5** | Kiểm tra tải vòng mở và mở rộng ngang theo quy mô đã chốt; `held-out` chạy một lần cho giao thức v1 (đã chạy sớm, `2026-12-23`; xem STATUS). |

Chi tiết exit gate từng milestone: [STATUS.md §1](../STATUS.md#1-trạng-thái-milestone-m0m5).
