# STATUS — Trạng thái Triển khai & Benchmark Ledger (`doc-understanding`)

> **Quy tắc bất biến:** Mọi ô trong **Benchmark Ledger** dưới đây **tuyệt đối không được điền số ước lượng**. Toàn bộ chỉ số khởi tạo là `TBD` và chỉ được cập nhật sau khi chạy script kiểm chứng thực tế kèm **Git SHA**, **Hardware Profile** và đường dẫn artifact JSON/Log tái lập. Số liệu trong [docs/research/](./docs/research/) là nghiên cứu trước khi code, **không** chép sang đây.

Last updated: `2026-12-20` (khởi tạo repo)

---

## 1. Trạng thái Milestone (`M0–M5`)

| Milestone | Phạm vi chính | Trạng thái | Điều kiện hoàn thành (Exit Gate) |
|---|---|---|---|
| **M0** | Khởi tạo repo: `README`, `STATUS` (toàn `TBD`), `LESSONS`, `CONVENTIONS`, `AGENTS`, `docs/01..03`, `docs/adr/ADR-001..004` (Proposed), `docs/research/R01..R03`, `ops/verify.sh` docs gate, CI, mẫu PR | **In progress** | `./ops/verify.sh` PASS, CI xanh trên `main`; chủ repo trả lời các câu hỏi mở ở §3 và duyệt (hoặc sửa) ADR-001..004 |
| **M1** | Bộ đánh giá + baseline mốc A trên một máy: 100–200 câu hỏi thật (chia `dev`/`held-out`), phân tích PDF tiếng Việt, BM25 âm tiết + cặp âm tiết, embedding int8, RRF, xếp hạng lại 20 đoạn; cổng `verify.sh` mở rộng (`ruff`, `mypy --strict`, `pytest`) | Not started | Recall@20 và nDCG@10 trên `dev` ghi vào Ledger; p95 mốc A trên máy mục tiêu ghi vào Ledger (mục tiêu `< 400 ms`, chưa phải cam kết) |
| **M2** | Chọn reranker trên đúng máy sẽ thuê (10/20/30 đoạn, int8 và bf16/AMX) + LambdaMART lọc ứng viên | Not started | Reranker được chọn vừa ngân sách `≤ 250 ms` p95 và không giảm nDCG@10 quá ngưỡng đặt trước ở [docs/03](./docs/03-EVALUATION-AND-BENCHMARKS.md) |
| **M3** | LLM stream sau mốc A (Qwen3-1.7B / 4B / Vi-Qwen2-3B-RAG, Q4_0, llama.cpp) + kiểm "ngữ cảnh đã đủ chưa" + trích dẫn bắt buộc | Not started | TTFT p95 đo ở 1 / 8 / 32 người dùng; faithfulness và tỉ lệ từ chối đúng trên `dev` |
| **M4** | Bộ đệm câu trả lời + cặp hỏi đáp soạn sẵn + bộ định tuyến "có cần LLM không" | Not started | Tỉ lệ trúng bộ đệm và tỉ lệ giữ ở mốc A đo trên lượng câu hỏi thật; so với một luật định tuyến đơn giản |
| **M5** | Kiểm tra tải và mở rộng ngang theo mức quy mô đã chốt ở §3 | Not started | p95 mốc A dưới ngưỡng ở QPS cao điểm đã chốt; held-out chạy **một lần** ở cuối |

## 2. Benchmark Ledger (Verified Real Measurements)

### 2.1. Chất lượng tìm kiếm và trả lời

| Chỉ số | Bộ dữ liệu / Split | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|
| Recall@20 (mốc A) | `dev` | `TBD` | `TBD` |
| nDCG@10 sau xếp hạng lại | `dev` | `TBD` | `TBD` |
| Faithfulness câu trả lời LLM | `dev` | `TBD` | `TBD` |
| Tỉ lệ từ chối đúng (câu không có đáp án) | `dev` | `TBD` | `TBD` |
| Toàn bộ chỉ số trên | `held-out` (chạy một lần) | `TBD` | `TBD` |

### 2.2. Độ trễ (p50 / p95, tính từ lúc máy chủ nhận câu hỏi)

| Mốc / Khâu | Cấu hình | Hardware Profile | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|---|
| Mốc A (đoạn trích có dẫn nguồn) | `TBD` | `TBD` | `TBD` | `TBD` |
| Mã hóa câu hỏi | `TBD` | `TBD` | `TBD` | `TBD` |
| BM25 + vector + RRF | `TBD` | `TBD` | `TBD` | `TBD` |
| Xếp hạng lại | `TBD` | `TBD` | `TBD` | `TBD` |
| Mốc B (chữ đầu tiên của LLM) | `TBD` | `TBD` | `TBD` | `TBD` |
| Mốc C (câu trả lời ~100 chữ) | `TBD` | `TBD` | `TBD` | `TBD` |

### 2.3. Tải, bộ đệm và định tuyến

| Chỉ số | Kịch bản | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|
| Tỉ lệ trúng bộ đệm | `TBD` | `TBD` | `TBD` |
| Tỉ lệ câu dừng ở mốc A (không gọi LLM) | `TBD` | `TBD` | `TBD` |
| p95 mốc A ở QPS cao điểm | `TBD` | `TBD` | `TBD` |

## 3. Câu hỏi mở (chặn M1)

Các câu dưới đây chưa có câu trả lời; thiết kế hiện tính cho ba mức giả định (nhỏ / vừa / lớn) ở [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md). Khi chủ repo trả lời, ghi kết quả vào đây kèm ngày và cập nhật PRD/ADR liên quan qua PR.

| # | Câu hỏi | Vì sao quan trọng | Trạng thái |
|---|---|---|---|
| Q1 | **Kích thước kho** (số tài liệu, số trang, số đoạn) | Quyết định cách lưu vector (int8 / nhị phân), số mảnh chỉ mục và có nạp thẳng vào ngữ cảnh được không | **Chưa biết** |
| Q2 | **QPS lúc cao điểm** và số người dùng đồng thời | Quyết định số nhân CPU cho LLM, là khoản chi phí lớn nhất | **Chưa biết** |
| Q3 | "Dưới 1 giây" là **mốc A, B hay C** | Mốc C (câu trả lời hoàn chỉnh) không vừa 1 giây trên CPU trừ khi trúng bộ đệm | **Chưa biết** |
| Q4 | **Loại tài liệu chính** (hợp đồng, báo cáo tài chính, tài liệu kỹ thuật, giáo trình, văn bản pháp luật…) và tỉ lệ bản scan / bảng / biểu đồ | Quyết định bộ phân tích PDF và có cần tìm theo ảnh trang không | **Chưa biết** |
| Q5 | Điều kiện **"chỉ CPU"** là do chi phí hay do quy định hạ tầng; tài liệu có được gửi ra API ngoài không | Quyết định ADR-004 (LLM tại chỗ hay qua API) | **Chưa biết** |
| Q6 | Ngôn ngữ chính (chỉ tiếng Việt, hay Việt + Anh) | Chọn embedding, reranker và cách tách từ | **Giả định** tiếng Việt là chính, chưa xác nhận |
| Q7 | Giấy phép mã nguồn của repo (các repo CV dùng `MIT`) | Repo đang **private** và chưa có `LICENSE` | **Chưa chốt** |
