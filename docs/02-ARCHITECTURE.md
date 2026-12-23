# 02 — Kiến trúc (`doc-understanding`)

- **Ngày lập:** `2026-12-20` · **Sửa lần 1:** `2026-12-20` theo [báo cáo audit](./audits/2026-12-20-AUDIT-REPORT.md)
- **Trạng thái:** thiết kế đã có mã chạy được (xem [STATUS.md](../STATUS.md)); các quyết định nằm ở [ADR-001..010](./adr/) (**Accepted** 001, 002, 004, 005, 007, 010; **Rejected** 006 cho kênh ngân hàng câu hỏi; **Deferred** 003, 008, 009, ngày `2026-12-23`, mỗi cái có điều kiện mở lại)
- **Nguồn chính:** [R03 — CPU dưới 1 giây](./research/03-CPU-SUB-SECOND-ARCHITECTURE.md) (bảng số và nguồn đầy đủ) và [R04 — Ý tưởng cải tiến xếp hạng](./research/04-IMPROVEMENT-IDEAS-RANKED.md)

> Mọi con số ms và vCPU dưới đây là **ngân sách thiết kế hoặc ước lượng**, suy từ số công bố và số tự đo ngoài repo (model trọng số ngẫu nhiên, máy 4 vCPU), **không phải** số đo của repo. Số thật ghi vào [STATUS.md](../STATUS.md). Cột "Nguồn" ghi rõ loại bằng chứng.

---

## 1. Ba mốc phản hồi

"Dưới 1 giây" được tách thành ba mốc, đo ở p95, tính từ lúc máy chủ nhận câu hỏi:

| Mốc | Người dùng thấy gì | Mục tiêu | Đánh giá khả thi trên CPU (chưa đo) |
|---|---|---|---|
| **A** | Đoạn trích đúng nhất, tô đậm câu trả lời, tên tài liệu và số trang; hoặc thông báo "không tìm thấy" khi không đoạn nào đủ điểm | `< 0,5 s` | Ước lượng là đạt ở mức nhỏ và vừa nếu đủ nhân (red-team ước cần khoảng gấp đôi số nhân so với bản đầu); **chưa có thiết kế đạt ở mức lớn** (BM25 âm tiết tăng chi phí theo cỡ kho và fan-out nhiều mảnh kéo dài đuôi độ trễ, xem §4, §6) |
| **B** | Token đầu tiên của câu trả lời LLM | `< 1 s` | Chỉ ở mức nhỏ, máy nhiều nhân, prompt ngắn và **không** có bước kiểm "ngữ cảnh đã đủ" bằng LLM trên đường đi (bước đó tốn 0,5–2 s, xem ADR-008) |
| **C** | Câu trả lời LLM hoàn chỉnh ~100 token | thường `1,5–4 s` | Không hứa dưới 1 giây, trừ khi trúng bộ đệm hoặc ngân hàng câu hỏi soạn sẵn |

## 2. Mức quy mô giả định (giả định thiết kế `2026-12-20`, chủ repo chưa có kho thật)

| Mức | Tài liệu | Số đoạn | Người dùng đồng thời | QPS cao điểm |
|---|---|---|---|---|
| **Khởi đầu** (thiết kế chính) | 10 nghìn | 500 nghìn | 50 | 5 |
| **Mở rộng** (phải giữ được mốc A) | 1 triệu | 50 triệu | 500 | 50 |
| Lớn (ngoài phạm vi hiện tại) | 10 triệu | 500 triệu | 5.000 | 500 |

Một "đoạn" khoảng 200–300 từ, trung bình 50 đoạn mỗi tài liệu.

### Kiến trúc khuyến nghị cho hai mốc (chờ chủ repo duyệt ADR)

| Thành phần | Mốc khởi đầu | Mốc mở rộng |
|---|---|---|
| Hạ tầng tìm kiếm | Một máy: Qdrant (vector dày + thưa) hoặc Postgres/pgvector + Tantivy/Lucene cho BM25; toàn bộ chỉ mục trong RAM | Cụm OpenSearch / Vespa / Qdrant chia theo tenant hoặc bộ sưu tập trước, rồi mới chia mảnh; vector int8 trong RAM hoặc NVMe gắn máy |
| Tìm kiếm (mốc A) | BM25 hai trường có dấu / bỏ dấu (ADR-007) + vector int8 HNSW + lọc quyền trong engine (ADR-005) + kết hợp có trọng số | Như khởi đầu, thêm vector nhị phân đã trừ trung bình + chấm lại int8, hạn chót từng mảnh |
| Xếp hạng lại + đọc đoạn | Reranker kiêm bộ đọc, 10–15 đoạn ≤ 180 token, trả đoạn trả lời + trang hoặc "không tìm thấy" (ADR-008) | Bản chưng cất nhỏ từ câu hỏi sinh tại lúc nạp (ADR-006) |
| LLM (nhịp 2, chỉ khi cần) | Gọi qua API Gateway nội bộ (ADR-004); chế độ `strict`: model 1,7–4B lượng tử hóa trên CPU, giải mã suy đoán + trích dẫn ép bằng grammar (ADR-009) | Gọi qua API Gateway nội bộ (ADR-004); gateway có thể đặt GPU nhỏ (L4) phía sau, red-team ước rẻ hơn CPU 5–15 lần ở mức này |
| Độ chính xác | Bộ đánh giá `dev`/`held-out` tiếng Việt (docs/03), đầu "có đáp án", trích dẫn bắt buộc | Thêm tinh chỉnh embedder/reranker từ câu hỏi sinh (ADR-006) |

## 3. Luồng nạp tài liệu (offline)

1. **Nhận file:** kiểm định dạng, kích thước, quyền truy cập; bộ phân tích chạy trong sandbox, có giới hạn thời gian và bộ nhớ (`DOC_INGEST_*`).
2. **Định tuyến theo loại trang** (`DOC_PARSE_*`): trang có lớp chữ → trích trực tiếp; trang scan → OCR; trang phức tạp (bảng, biểu đồ) → parser dạng VLM (PaddleOCR-VL-1.8, MinerU2.5-Pro; cần GPU, có thể thuê theo đợt). Chọn bằng 20–30 trang mẫu tiếng Việt. Lý do: red-team ước ở mức lớn (~300 triệu trang) chạy VLM parser cho mọi trang mất khoảng 39 nghìn giờ A100; trên CPU là hàng nghìn năm-nhân (ước lượng).
3. **Chuẩn hóa tiếng Việt** theo [ADR-007](./adr/ADR-007-vietnamese-normalisation-diacritic-insensitive-search.md) (NFC, vị trí dấu thanh, mã cũ TCVN3/VNI).
4. **Chia đoạn tối đa ~180 token của tokenizer reranker** (đo bằng tokenizer thật), gắn tiêu đề mục và tên tài liệu vào từng đoạn. Lý do: cắt 192 token sau khi chia 200–300 từ làm mất khoảng 30–45% đoạn (red-team, ước lượng tỉ lệ token/âm tiết).
5. **Gộp đoạn trùng gần nhau** (MinHash) trước khi lập chỉ mục.
6. **Cây mục lục** cho mỗi tài liệu.
7. **Chỉ mục:** BM25 hai trường (có dấu và bỏ dấu, âm tiết + cặp âm tiết; unigram quá phổ biến vẫn giữ trong chỉ mục, chỉ bỏ lúc hỏi); embedding tài liệu theo lô; **mọi bản ghi mang `tenant`, `acl_scope`, `doc_version`**.
8. **Sinh câu hỏi tại lúc nạp** theo [ADR-006](./adr/ADR-006-synthetic-question-engine-at-ingest.md): câu hỏi + câu trả lời ngắn + câu nguồn, lọc bằng reranker, dùng cho năm việc (mở rộng BM25, ngân hàng câu hỏi, tinh chỉnh embedder/reranker, nhãn cho bộ định tuyến). Câu trả lời trong ngân hàng phải qua kiểm tra bám nguồn trước khi được phục vụ.
9. **Cập nhật / xóa:** hàng đợi riêng, ghi mảnh mới rồi gộp; xóa tài liệu phải xóa cả trong chỉ mục, bộ đệm và ngân hàng câu hỏi theo `doc_version`. Ngân sách độ trễ cho "tài liệu mới có thể tìm thấy sau bao lâu" chờ chủ repo chốt.

## 4. Đường hỏi (online) và ngân sách thời gian

| Khâu | Ngân sách p95 | Cách đạt trên CPU | Nguồn |
|---|---|---|---|
| Chuẩn hóa câu hỏi, phát hiện câu gõ không dấu | `2 ms` | ADR-007 | Ước lượng |
| Bộ đệm kết quả tìm kiếm (khớp chính xác) | `5 ms` | Khóa = `tenant` + `acl_scope` + câu đã chuẩn hóa + `index_version` (ADR-005) | Ước lượng |
| Mã hóa câu hỏi | `30 ms` | Embedding cỡ `bge-m3` / `multilingual-e5-large-instruct`, ONNX int8 | Tự đo ngoài repo: ~24 ms p50, 4 vCPU |
| Bộ đệm câu trả lời gần nghĩa | `5 ms` | Sau khi có vector câu hỏi; ngưỡng riêng từng mục, khớp chính xác số, ngày, số điều, phủ định (ADR-005) | Ước lượng |
| BM25 | `10–35` ms-nhân (p50, một luồng) **mỗi 1 triệu đoạn được quét**; p95 đo được 17–51 ms | Hai trường, bỏ unigram phổ biến lúc hỏi (giữ trong bigram), giới hạn theo bộ sưu tập mặc định | Red-team đo Tantivy trên kho giả lập (chi phí tăng theo cỡ kho) |
| Vector | `20 ms` | HNSW int8, hoặc nhị phân **đã trừ trung bình** + chấm lại int8 **trong RAM** | Tự đo ngoài repo 1,0 ms / 300 nghìn; red-team: nhị phân thô recall@10 0,857, trừ trung bình 0,996 (vector giả lập) |
| Lọc quyền | trong engine | Lọc theo `acl_scope` **bên trong** BM25 và vector search, không lọc sau top-k (ADR-005) | Thiết kế |
| Gộp kết quả | `5 ms` | Fusion có trọng số hoặc RRF, chỉnh trên `dev` | Ước lượng |
| Fan-out nhiều mảnh, hàng đợi gom lô, đọc nội dung đoạn | `TBD` | Hạn chót từng mảnh, gửi trùng (hedged request) khi mảnh chậm, ít mảnh lớn hơn | Red-team: 32 mảnh với 0,2–1% mảnh bị chậm đẩy p95 từ 21 lên 64–142 ms (mô phỏng) |
| Xếp hạng lại | `150–250 ms` | **10–15 đoạn**, đoạn ≤ 180 token, model nhỏ chưng cất (ADR-008); cần đo trên máy thật | Red-team: 20 × 256 token mất 904 ms trên 4 vCPU int8 đã tối ưu; ~200 ms p95 cần khoảng 48 / 240 / 2.400 nhân ở ba mức (cho 30 đoạn × 224 token, bf16 AMX; ×1,5 nếu không có AMX) |
| Chọn câu trả lời trong đoạn, xác suất "có đáp án" | `20 ms` | Đầu ra phụ của reranker-reader (ADR-008) | Thiết kế |
| **Cộng đến mốc A** | **`~250–350 ms` + fan-out và hàng đợi (TBD)** | | Tổng các dòng có số ở mức nhỏ (BM25 ~5–18 ms cho 500 nghìn đoạn): khoảng 242–355 ms nếu chạy nối tiếp |
| LLM đọc prompt | `300–600 ms` mục tiêu | Prompt gồm câu bằng chứng (ước 150–300 token) thay vì 3–5 đoạn đầy đủ (ước 1,1–2,4 nghìn token tiếng Việt) | Red-team ước lượng token/âm tiết, cần đo |
| LLM viết 100 token | `1,5–3,5 s` | Stream; giải mã suy đoán chép từ ngữ cảnh (ADR-009) | Tự đo ngoài repo: 28 token/s, model 1,7B, 4 vCPU |

## 5. Bộ định tuyến và model quyết định

Chi tiết ở [ADR-003](./adr/ADR-003-decision-model-routing-local-first.md).

| Điểm quyết định | Model | Lợi ích (ước lượng) |
|---|---|---|
| Câu hỏi có cần gọi LLM không | Luật đơn giản trước; LightGBM trên điểm reranker, xác suất "có đáp án" và độ tin cậy của đoạn trả lời (ADR-008), loại câu hỏi | Mỗi câu không gọi LLM bớt khoảng 27 giây-nhân (model 1,7B theo số tự đo) |
| Lọc ứng viên trước reranker | LambdaMART trên điểm BM25, vector, vị trí, độ dài, tiêu đề mục | **0–33%** thời gian xếp hạng lại so với ngân sách 20–30 đoạn (bản trước ghi ~60% là so với 50 đoạn) |
| Đủ bằng chứng chưa hay nên từ chối | Đầu "có đáp án" của reranker-reader (ADR-008); decision model LLM chỉ khi đầu này kém hơn | Bỏ bước 0,5–2 s khỏi đường tới mốc B |

Nhãn huấn luyện cho bộ định tuyến và LambdaMART lấy từ tập `train` riêng và câu hỏi sinh tại lúc nạp (ADR-006), **không** lấy từ `dev` hay `held-out`.

## 6. Lưu chỉ mục và mở rộng

- Vector nhị phân (hoặc 2 bit) **sau khi trừ trung bình / xoay** + HNSW trong RAM; vector int8 để chấm lại cũng giữ **trong RAM hoặc NVMe gắn máy**, không dùng ổ mạng (chấm lại qua mmap là đọc trang tuần tự). Red-team ước toàn bộ chỉ mục mức lớn cần khoảng 1,4–1,8 TB RAM mỗi bản sao, không phải ~130 GB như bản đầu.
- BM25 âm tiết: chi phí tăng theo cỡ kho; mặc định giới hạn truy vấn theo bộ sưu tập hoặc tenant. Red-team ước BM25 riêng ở 500 triệu đoạn, 500 QPS cần hàng nghìn nhân nếu quét toàn kho.
- Mức nhỏ: một máy Qdrant (vector dày + thưa) hoặc Postgres/pgvector + engine BM25. Mức vừa: cụm Qdrant / OpenSearch / Vespa. Mức lớn: chưa có thiết kế đạt mốc A; cần chia theo tenant/bộ sưu tập trước khi chia mảnh.
- Tách nhóm máy độc lập (API, mã hóa, tìm kiếm, xếp hạng lại, LLM), gom lô động 5–10 ms, ghim CPU riêng cho từng worker (mặc định OpenVINO có thể ghim mọi worker vào cùng một nhân), mỗi NUMA node một tiến trình LLM. Một vCPU trên cloud là một siêu luồng: các khâu nhân ma trận có thể cần tới gấp đôi số vCPU trong bảng.
- Kiểm soát tải: khi hàng đợi LLM dài quá ngưỡng vẫn trả mốc A và báo câu trả lời đang được viết.

### Ước lượng số nhân (sửa sau audit, vẫn là ước lượng)

| Mức | Tìm kiếm + xếp hạng lại (bản đầu → red-team) | LLM 1,7B (bản đầu → red-team) |
|---|---|---|
| Nhỏ, 5 QPS | 24 → khoảng 48–64 vCPU | 70–175 → chưa tính lại |
| Vừa, 50 QPS | 230 → khoảng 310–500 vCPU | 700–1.750 → khoảng 1.400–2.800 vCPU |
| Lớn, 500 QPS | 2.300 → khoảng 7.800–21.000 vCPU | chưa tính lại |

Red-team so giá on-demand AWS (c7i khoảng 0,0446 USD/vCPU-giờ, một GPU L4 khoảng 0,805 USD/giờ) và ước ở mức vừa và lớn, sinh câu trả lời trên CPU đắt hơn khoảng 5–15 lần so với dùng vài GPU nhỏ (L4). Chủ repo đã trả lời Q5 (`2026-12-20`): phần tìm kiếm tối ưu cho CPU, còn LLM gọi qua API Gateway nội bộ, nên chọn CPU hay GPU cho LLM là việc cấu hình phía gateway.

## 7. LLM tại chỗ hay qua API

Xem [ADR-004](./adr/ADR-004-local-retrieval-optional-api-llm.md). Tìm kiếm, xếp hạng lại, lọc quyền và định tuyến chạy tại chỗ, tối ưu cho CPU; phần viết câu trả lời gọi qua API Gateway nội bộ chuẩn OpenAI (ứng viên: edge-llm-gateway), luôn gửi `Cache-Control: no-store` và chỉ gửi đoạn đã lọc quyền. `PRIVACY_MODE=strict` giữ mọi trích đoạn tại chỗ.

## 8. Bảo mật và an toàn

- Nội dung tài liệu được đưa vào prompt như dữ liệu không tin cậy, trong khối phân cách; câu trả lời không có trích dẫn hợp lệ trở thành câu từ chối (như `docs-qa`).
- Bộ phân tích PDF chạy trong sandbox; giới hạn kích thước, số trang, thời gian.
- Bộ đệm và ngân hàng câu hỏi theo khóa quyền (ADR-005); mỗi lần trúng bộ đệm kiểm lại quyền của các tài liệu được trích.

## 9. Câu hỏi còn mở ảnh hưởng kiến trúc

Q1 (kích thước kho), Q2 (QPS), Q3 (mốc nào là "dưới 1 giây"), Q4 (loại tài liệu), Q8 (quyền truy cập, tenant), Q9 (máy mục tiêu, ngân sách). Xem [STATUS.md §3](../STATUS.md#3-câu-hỏi-mở-chặn-m1).

## Hiện trạng triển khai (`2026-12-21`)

Phần dưới đây ghi **cái đã chạy được** để tách khỏi thiết kế ở trên; số đo ở [docs/benchmarks/](./benchmarks/) (bộ `smoke` do model soạn, máy 4 vCPU dùng chung; chưa phải số Ledger).

| Thành phần | Mã | Trạng thái |
|---|---|---|
| Phân tích PDF + chia đoạn 512/64 từ | `docu.parse`, `docu.chunking` | chạy; Docling, ~2 phút cho 90 trang |
| Nhúng | `docu.models.SentenceEmbedder` (mặc định `AITeamVN/Vietnamese_Embedding`, bge-m3 tinh chỉnh, bf16, **giữ dấu**; đổi bằng `DOCU_EMBED_MODEL`) | chạy trong tiến trình; giữ dấu nhất quán hơn hẳn bỏ dấu (Hit@5 bộ diễn đạt lại 0,74 so với 0,18 với cùng Qwen3), xem [vòng 16](./benchmarks/2026-12-21-m1-rerank-experiments.md) |
| Tìm lai + RRF | `docu.pipeline.HybridIndex`, `docu.sparse` (BM25 ngược), `docu.bm25` (tokenizer) | chạy; BM25 13 ms ở 60 nghìn đoạn (trước 1357 ms), vector chính xác 36 ms ở 500 nghìn đoạn ([docs/benchmarks](./benchmarks/2026-12-21-scaling.md)); mở rộng tới ~500 nghìn đoạn chưa đo trọn pipeline |
| Xếp hạng lại | `docu.models.CrossEncoderReranker` (mMiniLMv2, bf16/AMX), tùy chọn `DOCU_RERANK=1` | **tắt mặc định**: với bộ nhúng đúng không đo được lợi ích (dMRR −0,006…+0,005, CI chứa 0) và tốn ~150 ms |
| Lọc quyền (ADR-005) | lọc **trước** top-k trong cả vector lẫn BM25; khóa bộ đệm theo `tenant + acl_scope + index_version`, kiểm lại quyền khi trúng | chạy, có test rò rỉ quyền |
| Dịch vụ HTTP | `docu.service`, `docu.serve` | chạy; khóa API → tenant/nhóm; một luồng suy luận chuyên dụng hai mức ưu tiên (`docu.ops.InferenceThread`: truy vấn trước, nhúng khi nạp sau, lô 2 đoạn) |
| Chia mảnh theo tenant | `docu.shards.ShardedIndex` (`DOCU_SHARD_BY_TENANT=1`) | chạy, có test; 200 nghìn đoạn/10 tenant: 7,5 → 13,8 QPS; 500 nghìn đoạn: p99 183–272 ms so với 483–800 ms khi nạp liên tục |
| Nạp nền | `docu.jobs`, bộ phân tích `nice 10` + 2 luồng (`DOCU_PARSE_*`) | chạy; **chưa cô lập hoàn toàn**: Docling thật + nhúng khi nạp trong cùng tiến trình đưa p99 truy vấn lên ~0,6 s (từ 0,15 s). Triển khai thật nên chạy nạp trên bản sao/vCPU riêng (ghim lõi trong cùng tiến trình đã đo: không giúp, vòng 21c) |
| Tạo sinh | `docu.generation` + `docu.provider_http` qua gateway (ADR-004) | **chưa kiểm với gateway thật**; tắt mặc định |
| Câu hỏi sinh lúc nạp (ADR-006) | `docu.synth` | pilot không có lợi ích có ý nghĩa; **không** nằm trong đường truy vấn |
| Bộ định tuyến, bộ đệm câu trả lời gần nghĩa (M4), OCR/bản scan | — | chưa làm |

**Số đo cũ trên VM có AMX; trên máy mục tiêu AVX2 xem [đo trên AVX2](./benchmarks/2026-12-23-cpu-avx2.md): 500 nghìn đoạn chỉ 3,2 QPS, mức 5 QPS chưa đạt.**

**Số thực đo của pipeline** (4 vCPU, `bench/pipeline_eval.py`, cấu hình mặc định, 192 câu gốc + diễn đạt lại): truy xuất p50 `38–43 ms` / p95 `44–50 ms`; Hit@5 / MRR@5 `0,958 / 0,871` (gốc) và `0,802 / 0,679` (diễn đạt lại). Qua HTTP (cache và giới hạn tốc độ tắt): 1 client p50 `58–61 ms` / p95 `71 ms`, thông lượng bão hòa **~17–19 QPS**; mức khởi đầu 5 QPS (Q2) có dư địa ~3,5 lần **với kho 223 đoạn**; ở **500 nghìn đoạn** (kho tổng hợp, bộ nhúng thật) thông lượng bão hòa ~6,1–6,6 QPS từ 2 client (p95 422 ms ở 2 client, 287 ms ở 1 client) sau khi chuyển phép nhân vector sang `torch` và đặt `OPENBLAS_NUM_THREADS=1`, nên mức 5 QPS đạt với ~25% dư địa; mức cao hơn cần nhiều bản sao hoặc ≥ 8 vCPU ([scaling](./benchmarks/2026-12-21-scaling.md)). Số cũ (cấu hình có cross-encoder, ~5 QPS) đã thay thế.  

**Giới hạn đã biết:** một worker (model trong tiến trình); nạp tài liệu chặn truy vấn khi đang nhúng; vector tìm chính xác O(số đoạn) (ổn tới ~500 nghìn đoạn, ANN/int8 cho hơn nữa); chưa có giới hạn tốc độ theo khóa (nên đặt ở gateway/ingress). `Dockerfile` đã build và chạy thử (`2026-12-21`): image 3,1 GB, chạy với uid 10001, nạp lại chỉ mục từ volume `/data` (cùng `index_version`, cùng Hit@5/MRR@5), ~1,9 GiB RAM, p50 249 ms / p95 360 ms ở 1 client; đã thêm job build vào CI nhưng job đó chưa chạy trên GitHub.
