# 02 — Kiến trúc (`doc-understanding`)

- **Ngày lập:** `2026-12-20`
- **Trạng thái:** `M0 Draft` — thiết kế đề xuất, chưa có code; các quyết định nằm ở [ADR-001..004](./adr/) (Proposed)
- **Nguồn chính:** [R03 — CPU dưới 1 giây](./research/03-CPU-SUB-SECOND-ARCHITECTURE.md) (bản đầy đủ có bảng số và nguồn); tài liệu này chỉ giữ phần thiết kế để code theo

> Mọi con số ms dưới đây là **ngân sách thiết kế** suy từ R03 (số công bố và số tự đo ngoài repo), không phải số đo của repo. Số thật ghi vào [STATUS.md](../STATUS.md).

---

## 1. Ba mốc phản hồi

"Dưới 1 giây" được tách thành ba mốc, đo ở p95, tính từ lúc máy chủ nhận câu hỏi:

| Mốc | Người dùng thấy gì | Mục tiêu | Khả thi trên CPU |
|---|---|---|---|
| **A** | Đoạn trích đúng nhất, tô đậm câu trả lời, tên tài liệu và số trang | `< 0,5 s` | Có, ở cả ba mức quy mô |
| **B** | Chữ đầu tiên của câu trả lời LLM | `< 1 s` | Mức nhỏ với máy CPU lớn; mức vừa/lớn cần rất nhiều nhân hoặc GPU/API |
| **C** | Câu trả lời LLM hoàn chỉnh ~100 chữ | thường `1,5–4 s` | Không hứa dưới 1 giây, trừ khi trúng bộ đệm hoặc cặp soạn sẵn |

## 2. Mức quy mô giả định (chờ Q1, Q2)

| Mức | Tài liệu | Số đoạn | Người dùng đồng thời | QPS cao điểm |
|---|---|---|---|---|
| Nhỏ | 10 nghìn | 500 nghìn | 50 | 5 |
| Vừa | 1 triệu | 50 triệu | 500 | 50 |
| Lớn | 10 triệu | 500 triệu | 5.000 | 500 |

Một "đoạn" khoảng 200–300 từ, trung bình 50 đoạn mỗi tài liệu.

## 3. Luồng nạp tài liệu (offline)

1. **Nhận file:** kiểm định dạng, kích thước, quyền truy cập (`DOC_INGEST_*`).
2. **Phân tích bố cục + OCR** (`DOC_PARSE_*`): ứng viên PaddleOCR-VL-1.8, MinerU2.5-Pro, Docling; chọn bằng 20–30 trang mẫu tiếng Việt có scan và bảng (giữ đúng dấu và cấu trúc bảng).
3. **Chia đoạn + gắn tiêu đề mục và tên tài liệu** vào từng đoạn (kiểu DRiLL / contextual retrieval); chia theo độ dài hoặc đệ quy là đủ cho baseline.
4. **Cây mục lục** cho mỗi tài liệu (dùng cho agent ở nhịp hai và sinh cặp hỏi đáp).
5. **Chỉ mục:** BM25 âm tiết + cặp âm tiết; embedding tài liệu theo lô (có thể thuê GPU tạm, miễn câu hỏi và tài liệu dùng cùng model).
6. **Cặp hỏi đáp soạn sẵn:** LLM đọc từng mục, sinh câu hỏi thường gặp kèm câu trả lời có trích dẫn.
7. **Cập nhật kho:** hàng đợi riêng, ghi mảnh mới rồi gộp, xóa bộ đệm câu trả lời liên quan tài liệu vừa đổi.

## 4. Đường hỏi (online) và ngân sách thời gian

| Khâu | Ngân sách p95 | Cách đạt trên CPU |
|---|---|---|
| Bộ đệm (trùng khớp + gần nghĩa) | `5 ms` | Bảng băm / Redis; so vector câu hỏi với câu đã gặp, ngưỡng cao |
| Chuẩn hóa + tách âm tiết tiếng Việt | `2 ms` | Chuẩn hóa dấu, cách gõ dấu, âm tiết + cặp âm tiết |
| Mã hóa câu hỏi | `30 ms` | Embedding cỡ `bge-m3` / `multilingual-e5-large-instruct`, ONNX int8 |
| BM25 | `20 ms` | Lucene / Tantivy / Vespa, chia mảnh |
| Vector | `20 ms` | HNSW int8, hoặc vector nhị phân + chấm lại int8 |
| Gộp RRF + lọc quyền | `5 ms` | Trong bộ nhớ |
| Xếp hạng lại | `150–250 ms` | 20–30 đoạn, cắt `~192` token, model cỡ base int8, máy ≥ 16 nhân |
| Chọn và tô đậm câu trả lời trong đoạn | `20 ms` | Câu điểm cao nhất trong đoạn đầu |
| **Cộng đến mốc A** | **`~300–350 ms`** | |
| LLM đọc prompt ~800 token | `300–600 ms` | Model 1,5–3B lượng tử hóa, 3–5 đoạn, một socket nhiều nhân |
| LLM viết 100 token | `1,5–3,5 s` | Stream từng chữ |

## 5. Bộ định tuyến và model quyết định

Chi tiết lý do ở [ADR-003](./adr/ADR-003-decision-model-routing-local-first.md).

| Điểm quyết định | Model | Lợi ích |
|---|---|---|
| Câu hỏi có cần gọi LLM không | LightGBM trên điểm reranker, độ chênh đoạn 1–2, loại câu hỏi; hoặc decision model 0,6–1,7B đọc câu hỏi | Lớn nhất: mỗi câu không gọi LLM bớt 10–25 giây-nhân |
| Đi đường nào: bộ đệm, tìm thường, hay agent theo mục lục (nhịp hai) | Như trên + độ giống với câu trong bộ đệm | Chỉ câu khó mới tốn công đọc nhiều bước |
| Lọc 200 ứng viên còn 20 trước reranker | LambdaMART trên điểm BM25, vector, vị trí, độ dài, tiêu đề mục | Bớt ~60% khâu đắt nhất của phần tìm kiếm |
| Đủ bằng chứng chưa hay nên từ chối | Decision model nhỏ đọc câu hỏi + 3 đoạn đầu (kiểu Sufficient Context) | Giảm trả lời bịa; chỉ chạy trên đường có gọi LLM |

Bộ định tuyến luôn được so với một luật đơn giản trên cùng bộ câu hỏi; không bật mặc định nếu không hơn luật đó.

## 6. Lưu chỉ mục và mở rộng

- Vector nhị phân (hoặc 2 bit) + HNSW trong RAM, int8 trên SSD để chấm lại 100–200 ứng viên. Cần kiểm recall với model embedding đã chọn trước khi dùng nhị phân.
- Mức nhỏ: một máy Qdrant (vector dày + thưa) hoặc Postgres/pgvector + engine BM25. Mức vừa: cụm Qdrant / OpenSearch / Vespa 8–16 mảnh. Mức lớn: Vespa hoặc OpenSearch vài chục mảnh có bản sao.
- Tách nhóm máy độc lập (API, mã hóa, tìm kiếm, xếp hạng lại, LLM), gom lô động 5–10 ms cho mã hóa và xếp hạng lại, mỗi NUMA node một tiến trình LLM.
- Kiểm soát tải: khi hàng đợi LLM dài quá ngưỡng vẫn trả mốc A và báo câu trả lời đang được viết.

## 7. LLM tại chỗ hay qua API

Xem [ADR-004](./adr/ADR-004-local-retrieval-optional-api-llm.md). Tóm tắt: tìm kiếm, xếp hạng lại và định tuyến luôn chạy tại chỗ; phần viết câu trả lời chạy tại chỗ mặc định, chỉ gọi API khi chủ repo xác nhận tài liệu được phép gửi ra ngoài (Q5).

## 8. Câu hỏi còn mở ảnh hưởng kiến trúc

Q1 (kích thước kho), Q2 (QPS cao điểm), Q3 (mốc nào là "dưới 1 giây"), Q4 (loại tài liệu), Q5 (vì sao chỉ CPU, có được gửi API không). Xem [STATUS.md §3](../STATUS.md#3-câu-hỏi-mở-chặn-m1).
