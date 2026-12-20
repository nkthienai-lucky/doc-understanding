# R03 — Hỏi đáp tài liệu trên CPU dưới 1 giây: kiến trúc và ngân sách thời gian

- **Ngày nghiên cứu:** `2026-12-20` (số liệu đối chiếu đến ngày này)
- **Loại tài liệu:** Pre-Code Research (ghi chú nghiên cứu trước khi viết code, **không phải** số đo của repo này; số trong đây **không** được chép vào Benchmark Ledger của [STATUS.md](../../STATUS.md))
- **Bản gốc:** Claude Doc "Hỏi đáp tài liệu trên CPU dưới 1 giây: kiến trúc và ngân sách thời gian" (bản này là bản chuẩn hóa đưa vào repo; khi hai bản lệch nhau, bản trong repo được cập nhật qua PR)
- **Liên quan:** [R01](./01-RAG-VS-ALTERNATIVES.md) · [R02](./02-RAG-IMPROVEMENT-PAPERS.md) · [docs/02 — Kiến trúc](../02-ARCHITECTURE.md) · [ADR-002](../adr/ADR-002-heavy-work-at-ingest-time-two-beat-response.md) · [ADR-003](../adr/ADR-003-decision-model-routing-local-first.md) · [ADR-004](../adr/ADR-004-local-retrieval-optional-api-llm.md)

---

> **Ghi chú repo về "Số đo tự chạy":** các số "tự đo" trong tài liệu này được chạy ngày `2026-12-20` trên máy ảo 4 vCPU với **model trọng số ngẫu nhiên** cùng cấu trúc, ngoài repo này, không có Git SHA hay artifact. Chúng chỉ là số tham khảo cho thiết kế, không phải số đo của `doc-understanding` và không được chép vào Benchmark Ledger.

Trên CPU, phần tìm kiếm và trả về đoạn trích có dẫn nguồn làm được trong khoảng 0,3–0,4 giây p95, kể cả khi kho lên hàng trăm triệu đoạn. Phần LLM viết trọn câu trả lời thì không vừa 1 giây trên CPU: chỉ có thể cho chữ đầu tiên hiện ra dưới 1 giây, với model 1,5–4B lượng tử hóa, ngữ cảnh ngắn và ít người dùng cùng lúc.

Vì vậy thiết kế đề xuất trả lời làm hai nhịp. Nhịp một, dưới 0,5 giây: đoạn trích đúng nhất, tô đậm câu trả lời, kèm trang nguồn. Nhịp hai: câu trả lời tổng hợp được stream ra, hoặc lấy ngay từ bộ nhớ đệm nếu câu hỏi đã gặp. Mọi việc nặng (phân tích PDF, agent đọc mục lục, sinh sẵn cặp hỏi đáp) dồn về lúc nạp tài liệu. Một bộ định tuyến nhỏ (LightGBM hoặc decision model) quyết định câu hỏi nào không cần gọi LLM; đây là cách tiết kiệm CPU lớn nhất.

Tài liệu này nối tiếp [R01 — RAG và các hướng thay thế](./01-RAG-VS-ALTERNATIVES.md) và [R02 — Các nghiên cứu mạnh nhất về cải thiện RAG](./02-RAG-IMPROVEMENT-PAPERS.md). Số liệu gồm số đã công bố (ghi rõ tự công bố hay đo độc lập) và số mình tự đo trên máy ảo 4 nhân.

## Giả định về quy mô và thời gian phản hồi

Bạn chưa nêu kích thước kho và số người dùng, nên tài liệu tính cho ba mức dưới đây. Một “đoạn” là khoảng 200–300 từ, trung bình 50 đoạn mỗi tài liệu.

| Mức | Tài liệu | Số đoạn | Người dùng đồng thời | Câu hỏi mỗi giây lúc cao điểm |
| --- | --- | --- | --- | --- |
| Nhỏ | 10 nghìn | 500 nghìn | 50 | 5 |
| Vừa | 1 triệu | 50 triệu | 500 | 50 |
| Lớn | 10 triệu | 500 triệu | 5.000 | 500 |

“Phản hồi dưới 1 giây” được tách thành ba mốc, đo ở p95 (95% câu hỏi nhanh hơn mức này), tính từ lúc máy chủ nhận câu hỏi, chưa gồm đường mạng:

- **Mốc A, kết quả tra cứu:** đoạn trích đúng nhất, tô đậm câu trả lời, kèm tên tài liệu và số trang. Mục tiêu dưới 0,5 giây. Làm được ở cả ba mức.
- **Mốc B, chữ đầu tiên của câu trả lời LLM:** mục tiêu dưới 1 giây. Làm được ở mức nhỏ với máy CPU lớn; ở mức vừa và lớn cần rất nhiều nhân CPU hoặc chuyển phần này sang GPU.
- **Mốc C, câu trả lời LLM hoàn chỉnh khoảng 100 chữ:** trên CPU thường mất 1,5–4 giây. Không nên hứa dưới 1 giây, trừ khi câu trả lời lấy từ bộ nhớ đệm hoặc từ cặp hỏi đáp soạn sẵn.

## Ngân sách thời gian từng khâu

Đến mốc A (đoạn trích có dẫn nguồn) cần khoảng 250–350 ms p95 theo tổng các dòng ngân sách bên dưới (chưa gồm hàng đợi gom lô, fan-out nhiều mảnh và đọc nội dung đoạn) [sửa sau audit], dư so với 1 giây; khâu xếp hạng lại chiếm phần lớn. Phần còn lại của 1 giây chỉ đủ cho LLM nếu prompt ngắn và máy có nhiều nhân.

| Khâu | Ngân sách p95 | Cách đạt trên CPU | Bằng chứng |
| --- | --- | --- | --- |
| Bộ nhớ đệm (trùng khớp và gần nghĩa) | 5 ms | Redis hoặc bảng băm trong bộ nhớ; so vector câu hỏi với câu đã gặp | Tra khóa cỡ mili giây; không cần đo |
| Chuẩn hóa và tách từ tiếng Việt | 2 ms | Chuẩn hóa dấu, tách âm tiết và cặp âm tiết | RDRsegmenter khoảng 62 nghìn từ/giây một luồng (tự công bố) |
| Mã hóa câu hỏi thành vector | 30 ms | Model cỡ bge-m3, ONNX int8 | Tự đo: 24 ms p50 trên 4 vCPU; Intel báo dưới 20 ms cho model cỡ large (tự công bố) |
| Tìm BM25 | 20 ms | Lucene, Tantivy hoặc Vespa, chia mảnh | Tự đo: 4,3 ms p50 trên 300 nghìn đoạn với bm25s |
| Tìm vector | 20 ms | HNSW int8, hoặc vector nhị phân + chấm lại bằng int8 | Tự đo: 1,0 ms trên 300 nghìn; Qdrant báo p95 0,5–2,1 ms trên 523 nghìn (nhà làm); ScyllaDB báo p99 5,5–14,6 ms (k=10) và 7,8–15,2 ms (k=100) trên 10 triệu vector 768 chiều f32, máy Graviton (nhà làm) [sửa sau audit] |
| Gộp kết quả (RRF) và lọc quyền truy cập | 5 ms | Tính trong bộ nhớ | Không cần đo |
| Xếp hạng lại | 150–250 ms | 20–30 đoạn, cắt còn khoảng 192 token, model cỡ base int8, máy 16 nhân trở lên [sửa sau audit: red-team mô phỏng 16 nhân cho p95 ≈ 1,3 s ở 5 QPS; cần khoảng 48 nhân] | Tự đo: 650 ms cho 20 đoạn trên 4 vCPU (đồ thị chưa tối ưu); Qdrant báo 131–191 ms cho 30 đoạn với jina-reranker-v2 trên 14 nhân (nhà làm) |
| Chọn và tô đậm câu trả lời trong đoạn | 20 ms | Lấy câu có điểm cao nhất trong đoạn đầu | Ước lượng |
| **Cộng đến mốc A** | **khoảng 250–350 ms** (tổng các dòng trên là 252–352 ms; chưa gồm hàng đợi gom lô, fan-out mảnh, đọc nội dung đoạn) [sửa sau audit] |  |  |
| LLM: đọc prompt (prefill), 800 token | 300–600 ms | Model 1,5–3B, prompt chỉ 3–5 đoạn, một socket nhiều nhân | SGLang: Llama-3.2-3B, 1.024 token, chữ đầu tiên sau 268 ms trên 1 socket Xeon 6980P 128 nhân (Intel/LMSYS, nhà làm); tự đo: 4 giây với model 1,7B trên 4 vCPU |
| LLM: viết 100 token | 1,5–3,5 giây | Stream từng chữ cho người dùng | SGLang: 17 ms/token với model 3B (nhà làm); tự đo: 28 token/giây với 1,7B trên 4 vCPU |

Đường mạng giữa người dùng và máy chủ (thường 30–100 ms trong nước) cộng thêm vào mọi mốc. Khi nhiều người hỏi cùng lúc, LLM chậm đi nhiều nhất: một báo cáo của Lenovo với model 8B trên Xeon 6 cho thấy chữ đầu tiên dưới 200 ms khi 1–8 người dùng, nhưng khoảng 2 giây khi 128 người (đối tác của Intel công bố).

## Sinh câu trả lời bằng LLM trên CPU

LLM là khâu duy nhất không vừa 1 giây trên CPU. Vấn đề chính là bước đọc prompt: một prompt RAG 1.000 token với model 1,7B mất 4 giây trên máy 4 vCPU mình đo, và cần cả một socket Xeon 128 nhân mới xuống khoảng 0,3 giây với model 3B. Thêm nhân giúp bước đọc prompt nhưng gần như không giúp tốc độ viết: tốc độ viết dừng tăng sau khoảng 16 luồng (Qwen3-0.6B trên EPYC 7642; số do tác giả llm.asm tự công bố, chưa có tái lập độc lập) [sửa sau audit].

Các cách giảm thời gian, xếp theo mức chắc chắn:

1. **Trả đoạn trích trước, câu trả lời viết sau:** người dùng thấy bằng chứng ở mốc A, còn câu trả lời của LLM được stream ra sau. Không cần LLM nhanh hơn, chỉ cần giao diện hai nhịp.
2. **Bộ nhớ đệm câu trả lời:** lưu câu trả lời theo câu hỏi đã chuẩn hóa, và theo câu hỏi gần nghĩa với ngưỡng cao. Một thử nghiệm phát lại của AWS trên 63.796 câu hỏi Chatbot Arena có 56% câu trúng bộ đệm ở ngưỡng 0,95, thời gian trung bình 1,84 giây so với 4,35 giây khi không có bộ đệm, độ chính xác 92,6% nên khoảng 7% câu trúng bộ đệm nhận câu trả lời sai (nhà làm, phát lại, không phải số đo thật trong sản phẩm) [sửa sau audit; con số 0,11 so với 6,5 giây trước đây chỉ là một câu ví dụ]. Câu hỏi về tài liệu đa dạng hơn, nên coi 56% là mức trần và phải đo cả tỉ lệ trả sai.
3. **Soạn sẵn cặp hỏi đáp lúc nạp tài liệu:** cho LLM đọc từng mục và sinh các câu hỏi thường gặp kèm câu trả lời có trích dẫn. Câu hỏi khớp một cặp soạn sẵn thì trả lời ngay, không gọi LLM.
4. **Prompt ngắn:** chỉ đưa 3–5 đoạn tốt nhất sau xếp hạng lại, khoảng 600–800 token, và có thể cắt câu thừa bằng XProvence (bỏ 50–80% ngữ cảnh, tự công bố). Thời gian đọc prompt giảm gần tỉ lệ thuận với số token.
5. **Model nhỏ lượng tử hóa:** Qwen3-1.7B hoặc Qwen3-4B ở Q4\_0 với llama.cpp, hoặc int4/int8 với OpenVINO. Bản Vi-Qwen2-1.5B-RAG và 3B-RAG của AITeamVN được tinh chỉnh cho RAG tiếng Việt (biết từ chối khi tài liệu không có đáp án), nhưng chưa có điểm đánh giá công khai cho hai cỡ này. Theo báo cáo của Qwen, điểm tiếng Việt của 0,6B thấp hơn hẳn 1,7B và 4B, nên không nên dùng 0,6B để viết câu trả lời.
6. **Dùng lại KV cache:** llama.cpp và vLLM tự giữ phần đầu prompt giống nhau (lời dặn hệ thống). Lưu sẵn KV cache cho từng đoạn (TurboRAG giảm thời gian ra chữ đầu 8,6 lần nhưng phải tinh chỉnh model; CacheBlend giảm 2,2–3,3 lần) mới chỉ được đo trên GPU.
7. **Giải mã suy đoán:** DFlash trên vLLM CPU tăng tốc độ viết 3,9 lần với model 9B trên Xeon 32 nhân (tác giả Intel). Prompt lookup, tức đoán trước bằng cách chép chữ từ ngữ cảnh, tăng trung bình 2,4 lần với hỏi đáp dựa trên ngữ cảnh, nhưng mới đo trên GPU. Mức lợi giảm khi nhiều người dùng cùng lúc.

Intel đã ngừng hỗ trợ IPEX từ cuối 3/2026 và lưu trữ IPEX-LLM ngày 28/1/2026, nên không nên dựng hệ mới trên hai thư viện này. Lựa chọn còn được bảo trì là llama.cpp, OpenVINO GenAI, vLLM bản CPU và SGLang bản CPU.

Khi tải lớn, chạy LLM trên CPU là phần tốn kém nhất (xem phần mở rộng). Nếu bắt buộc chỉ dùng CPU, cách thực tế là: mốc A cho mọi câu hỏi, câu trả lời từ bộ đệm hoặc cặp soạn sẵn cho câu hỏi lặp lại, và LLM chỉ chạy cho phần còn lại.

## Embedding và reranker cho tiếng Việt trên CPU

Mã hóa câu hỏi rẻ, nên dùng được model embedding chất lượng cao; xếp hạng lại đắt, nên phải chọn model nhỏ và giới hạn số đoạn. Tài liệu được mã hóa lúc nạp, có thể chạy theo lô hoặc thuê GPU tạm thời, miễn là câu hỏi và tài liệu dùng cùng một model.

| Model | Cỡ | Vai trò | Chất lượng tiếng Việt | Ghi chú cho CPU |
| --- | --- | --- | --- | --- |
| multilingual-e5-large-instruct | 560M | Embedding | VN-MTEB tổng 67,99, truy xuất 40,88 (đo độc lập) | Cao nhất trong VN-MTEB; mã hóa câu hỏi khoảng 24 ms int8 trên 4 vCPU (tự đo, cỡ tương đương) |
| bge-m3 | 568M | Embedding, có cả vector thưa | VN-MTEB 64,90, truy xuất 39,84 (độc lập); MKQA tiếng Việt Recall@100 76,9 khi gộp ba chế độ (tự công bố) | Một lần chạy cho cả vector dày và vector thưa thay BM25 phụ; không hỗ trợ cắt chiều |
| AITeamVN Vietnamese\_Embedding | 568M | Embedding | Zalo Legal MRR@10 0,818 so với 0,682 của bge-m3 (tự công bố); nhưng VN-MTEB chỉ 63,34, truy xuất 34,18 (độc lập) | Mạnh ở văn bản pháp luật, yếu hơn ở dữ liệu chung: phải thử trên kho của bạn |
| multilingual-e5-small | 118M | Embedding | VN-MTEB 60,66, truy xuất 34,12 (độc lập) | Khoảng 9 ms int8 (tự đo); dùng khi CPU rất hạn chế |
| Qwen3-Embedding-0.6B | 600M | Embedding | Chưa có trong VN-MTEB | Cắt chiều được (MRL) để giảm bộ nhớ chỉ mục; cắt chiều không làm mã hóa nhanh hơn |
| jina-reranker-v2-base-multilingual | 278M | Xếp hạng lại | Chưa có điểm tiếng Việt công khai | 30 đoạn: p50 131–191 ms trên MacBook M4 Max 14 nhân (Qdrant đo; p50 trên laptop ARM, không phải p95 trên máy chủ x86) [sửa sau audit] |
| bge-reranker-v2-m3 và AITeamVN Vietnamese\_Reranker | 568M | Xếp hạng lại | Bản AITeamVN: Zalo Legal MRR@10 0,867 (tự công bố) | Tự đo: 1,67 giây cho 20 đoạn × 256 token int8 trên 4 vCPU; chỉ hợp khi có máy rất nhiều nhân hoặc ít đoạn |
| mxbai-rerank xsmall / base | 70M / 200M | Xếp hạng lại | Chưa rõ tiếng Việt | 2,4 / 5,4 ms mỗi đoạn khi lượng tử hóa (Vespa đo, phần cứng không ghi) |

Ba điểm thực hành:

- **Lượng tử hóa int8 là bắt buộc:** tự đo nhanh hơn 3–5 lần so với fp32; một nghiên cứu 8/2026 trên XLM-RoBERTa (cùng họ với bge-m3) đo nhanh 2,2–5,4 lần, mất dưới 1% độ chính xác. CPU Intel có AMX chạy bf16 và int8 nhanh hơn nữa.
- **Giới hạn xếp hạng lại ở 20–30 đoạn, cắt mỗi đoạn còn khoảng 192 token:** Vespa cũng khuyên 25–50 đoạn trên CPU. Đây là nút thắt lớn nhất của phần tìm kiếm.
- **Nếu reranker vẫn quá chậm:** tinh chỉnh một reranker nhỏ (cỡ e5-small) từ reranker lớn bằng dữ liệu câu hỏi của bạn, hoặc dùng late interaction kiểu ColBERT; bài LIRK-Bench (12/2026) đo phần chấm điểm MaxSim chỉ chiếm 0,4% thời gian của một lần gọi tìm kiếm trong agent; tác giả nói số này không chứng minh được tăng tốc đầu cuối [sửa sau audit].

## Chỉ mục mở rộng trên CPU

Tìm kiếm không phải nút thắt khi kho lớn, miễn là vector được nén và chỉ mục được chia mảnh. Vấn đề chính là bộ nhớ: 500 triệu đoạn với vector 1.024 chiều dạng float32 cần khoảng 2 TB RAM, dạng nhị phân chỉ khoảng 64 GB.

| Cách lưu vector 1.024 chiều | Bộ nhớ mỗi đoạn | 50 triệu đoạn | 500 triệu đoạn | Ghi chú |
| --- | --- | --- | --- | --- |
| float32 | 4.096 byte | khoảng 205 GB | khoảng 2 TB | Chỉ để chấm lại điểm, nên để trên SSD |
| int8 | 1.024 byte | khoảng 51 GB | khoảng 512 GB | Mất rất ít độ chính xác |
| Nhị phân (1 bit mỗi chiều) | 128 byte | khoảng 6,4 GB | khoảng 64 GB | Qdrant đo recall@10 0,94 khi chấm lại, 0,79 khi không (nhà làm) |
| Đồ thị HNSW (M=16) | khoảng 128 byte | khoảng 6,4 GB | khoảng 64 GB | Cộng thêm vào cách lưu vector |

Cách đề xuất: giữ vector nhị phân (hoặc 2 bit) và đồ thị HNSW trong RAM, giữ int8 trên SSD để chấm lại 100–200 ứng viên. Qdrant đo cách nhị phân nhanh hơn float32: p95 0,48 ms so với 2,1 ms. Cần kiểm tra trước với model embedding đã chọn, vì Qdrant thấy nhị phân chỉ đạt recall mục tiêu khi các chiều của vector không lệch dấu nhiều. Với kho tỷ đoạn, DiskANN của Microsoft báo trên 5.000 truy vấn mỗi giây, dưới 3 ms, với 64 GB RAM cộng SSD (tự công bố, 2019).

Về BM25 cho tiếng Việt:

- **Đánh chỉ mục cả âm tiết và cặp âm tiết liền nhau:** cách này không cần tách từ, chịu được lỗi tách từ, và cặp âm tiết bắt được phần lớn từ ghép. Mình chưa tìm thấy nghiên cứu so cách này với tách từ bằng VnCoreNLP hay PyVi, nên cần thử trên bộ đánh giá.
- **Tách từ, nếu dùng, chạy lúc nạp:** RDRsegmenter tách khoảng 62 nghìn từ mỗi giây một luồng (tự công bố), nên với câu hỏi 20 từ chỉ tốn dưới 1 ms.
- **Engine:** Lucene (Elasticsearch, OpenSearch), Tantivy và Vespa đều chạy BM25 trên hàng trăm triệu đoạn với độ trễ hàng chục mili giây khi chia mảnh. [Sửa sau audit: với chỉ mục âm tiết tiếng Việt, âm tiết phổ biến có mặt ở gần như mọi đoạn nên chi phí tăng theo cỡ kho; red-team đo Tantivy trên kho Zipf giả lập 36,4 ms p50 / 50,8 ms p95 cho 1 triệu đoạn, một luồng, và nhanh gấp 3 khi bỏ unigram phổ biến (giữ trong bigram). Xem ADR-007.] Theo bài so sánh của một kỹ sư Lucene (bài 4/2025, phần về Lucene 10.3 được bổ sung 11/2025 [sửa sau audit]), Lucene 10.3 và Tantivy nay ngang nhau ở hầu hết loại truy vấn.

Chọn hệ thống theo mức:

- **Nhỏ:** một máy chạy Qdrant (có cả vector thưa và vector dày) hoặc Postgres với pgvector cộng một engine BM25. Toàn bộ chỉ mục nằm gọn trong RAM.
- **Vừa:** cụm Qdrant, OpenSearch hoặc Vespa, chia 8–16 mảnh, mỗi mảnh vài triệu đến chục triệu đoạn.
- **Lớn:** Vespa hoặc OpenSearch chia vài chục mảnh, có bản sao cho mỗi mảnh. Vespa chạy được cả xếp hạng lại bằng ONNX ngay trên nút chứa dữ liệu, bớt một lần chuyển dữ liệu qua mạng.

## Kiến trúc đề xuất

Mọi việc tốn LLM hoặc tốn nhiều phép tính chạy lúc nạp tài liệu; đường hỏi chỉ còn tra bộ đệm, tìm lai, xếp hạng lại rồi trả đoạn trích, và LLM chạy sau như nhịp thứ hai.

```mermaid
flowchart LR
  subgraph Ingest["Lúc nạp tài liệu (offline, được phép chậm)"]
    P[PDF / scan] --> PARSE[Phân tích bố cục + OCR<br/>giữ mục, bảng, số trang]
    PARSE --> CHUNK[Chia đoạn + gắn tiêu đề mục]
    CHUNK --> EMB[Embedding tài liệu<br/>theo lô, có thể thuê GPU tạm]
    CHUNK --> BM[Chỉ mục BM25<br/>âm tiết + cặp âm tiết]
    PARSE --> TOC[Cây mục lục]
    PARSE --> FAQ[LLM sinh sẵn cặp hỏi đáp<br/>có trích dẫn]
  end
  subgraph Store["Lưu trữ"]
    VEC[(Vector nhị phân + HNSW trong RAM<br/>int8 trên SSD để chấm lại)]
    LEX[(BM25)]
    QA[(Cặp hỏi đáp soạn sẵn)]
    CACHE[(Bộ đệm câu trả lời)]
  end
  EMB --> VEC
  BM --> LEX
  FAQ --> QA
  subgraph Query["Đường hỏi (online)"]
    Q[Câu hỏi] --> C{Trúng bộ đệm /<br/>cặp soạn sẵn?}
    C -- có --> ANS[Trả lời ngay, không gọi LLM]
    C -- không --> HYB[Mã hóa câu hỏi + BM25 + vector<br/>gộp RRF, lọc quyền]
    HYB --> RR[Xếp hạng lại 20–30 đoạn]
    RR --> A[Mốc A: đoạn trích + tô đậm + trang nguồn<br/>p95 dưới 0,5 giây]
    A --> R{Bộ định tuyến:<br/>cần LLM?}
    R -- không --> DONE[Dừng ở mốc A]
    R -- có --> LLM[LLM đọc 3–5 đoạn, stream câu trả lời<br/>mốc B / C]
    LLM --> CACHE
  end
  VEC --> HYB
  LEX --> HYB
  QA --> C
  CACHE --> C
```

*Sơ đồ vẽ lại từ hình trong bản gốc: việc nặng làm lúc nạp tài liệu, đường hỏi chỉ còn tìm và xếp hạng.*

Câu hỏi trúng bộ đệm hoặc trúng một cặp hỏi đáp soạn sẵn được trả lời ngay mà không gọi LLM. Câu hỏi trượt đi qua tìm lai và xếp hạng lại để ra mốc A; LLM chỉ đọc 3–5 đoạn tốt nhất, và câu trả lời của nó được đưa lại vào bộ đệm.

## Mở rộng theo quy mô và chi phí

Phần tìm kiếm và xếp hạng lại mở rộng tuyến tính và vừa phải trên CPU. Phần LLM tốn khoảng 3–7 lần số nhân CPU so với toàn bộ phần tìm kiếm theo chính bảng dưới (70–175 so với 24) [sửa sau audit; bản trước ghi 5–10 lần], nên ở mức vừa và lớn đây là khoản quyết định chi phí.

Cách tính: mỗi câu hỏi tốn khoảng 2–2,5 giây-nhân cho tìm kiếm cộng xếp hạng lại 20 đoạn, và 10–25 giây-nhân cho LLM 1,7B đọc 800 token rồi viết 100 token, suy từ số tự đo trên 4 vCPU. [Sửa sau audit: chính số tự đo cho (800/256 + 100/28,1) × 4 vCPU ≈ 27 giây-nhân với model 1,7B; chỉ model 0,6B mới ở khoảng 12. Cột tìm kiếm bên dưới cũng chưa trừ 30% bộ đệm như cột LLM, và reranker cỡ bge-reranker-v2-m3 tốn khoảng 6,7 giây-nhân mỗi câu theo số tự đo. Xem docs/audits/2026-12-20-AUDIT-REPORT.md.] Giả định 30% câu hỏi được trả từ bộ đệm, và máy chạy ở 50% công suất để giữ p95. Đây là ước lượng thô để so thứ tự độ lớn, phải đo lại trên máy thật.

| Mức | RAM cho chỉ mục vector | vCPU cho tìm kiếm và xếp hạng lại | vCPU cho LLM | Cách triển khai |
| --- | --- | --- | --- | --- |
| Nhỏ, 5 câu/giây | dưới 1 GB | khoảng 24 | khoảng 70–175 | Một máy cho tìm kiếm, 2–4 máy 32–64 nhân cho LLM |
| Vừa, 50 câu/giây | khoảng 13 GB (+ 51 GB int8 trên SSD) | khoảng 230 | khoảng 700–1.750 | Cụm tìm kiếm 8–16 mảnh; nhóm máy LLM riêng có hàng đợi |
| Lớn, 500 câu/giây | khoảng 130 GB chia nhiều mảnh (+ 512 GB int8 trên SSD) | khoảng 2.300 | khoảng 7.000–17.500 | Vài chục mảnh có bản sao; LLM nên cân nhắc GPU |

Các nguyên tắc mở rộng ngang:

- **Tách thành các nhóm máy độc lập:** API không lưu trạng thái, nhóm mã hóa câu hỏi, cụm tìm kiếm chia mảnh, nhóm xếp hạng lại, nhóm LLM. Mỗi nhóm tăng số máy theo độ dài hàng đợi của riêng nó.
- **Gom lô động:** gom câu hỏi đến cùng lúc trong 5–10 ms rồi chạy một lượt cho mã hóa và xếp hạng lại. Intel báo nhanh 2,8 lần ở lô 1 và 7,9 lần ở lô 512 với bge-large, nhưng là IPEX + BF16 + AMX trên Xeon thế hệ 4 so với Xeon thế hệ 2, theo bài watsonx của Intel (đo 9/2024), không phải riêng AMX và dựa trên IPEX đã ngừng hỗ trợ (tự công bố) [sửa sau audit].
- **Mỗi NUMA node một tiến trình LLM:** trên máy hai socket, chạy một phiên bản llama.cpp mỗi socket thay vì một phiên bản cho cả máy; hai socket có thể chậm hơn một.
- **Kiểm soát tải:** khi hàng đợi LLM dài quá ngưỡng, vẫn trả mốc A và báo câu trả lời tổng hợp đang được viết. Người dùng luôn có kết quả dưới 1 giây.
- **Cập nhật kho không ảnh hưởng tìm kiếm:** nạp tài liệu mới ở hàng đợi riêng, ghi vào mảnh mới rồi gộp, và xóa bộ đệm câu trả lời liên quan đến tài liệu vừa đổi.

Về chi phí: giá mỗi vCPU khác nhau theo nhà cung cấp nên bảng chỉ đưa số nhân. Nếu điều kiện “chỉ CPU” đến từ chi phí chứ không phải từ quy định, nên so giá số nhân LLM ở bảng trên với vài GPU hoặc API LLM trước khi chốt.

## Kết hợp model quyết định

Có thể kết hợp, và chỗ lợi nhất là dùng model quyết định để bỏ bớt việc đắt: quyết định câu hỏi nào không cần gọi LLM, và cắt số đoạn phải xếp hạng lại. “Model quyết định” có hai nghĩa, cả hai đều dùng được, nhưng ở hai chỗ khác nhau.

- **Decision model kiểu mới (2026):** một LLM đọc đầu vào đúng một lượt rồi trả xác suất cho từng lựa chọn định sẵn (có/không, chọn một, chấm thang điểm), không viết chữ. Ví dụ: bài [Large Decision Models](https://arxiv.org/pdf/2610.15501) đo độ trễ trung vị giảm từ 7,38 giây xuống 40,6 ms, tức 182 lần, trên 2 GPU H100 (tự công bố); Jev của TypeSafe ([Red Hat giới thiệu](https://developers.redhat.com/articles/2026/09/28/run-decision-model-vllm-and-red-hat-ai)). Gemini Decision của Google thuộc loại này (xem phần ngay dưới). ([vLLM Semantic Router](https://arxiv.org/html/2603.04444) trước đây được xếp vào nhóm này là sai: đó là hệ định tuyến dựng từ tín hiệu heuristic và bộ phân loại encoder, từ dưới 1 ms đến 10–120 ms mỗi tín hiệu [sửa sau audit].) Các model được giới thiệu đều cỡ 4–35B và chỉ có số đo trên GPU.
- **Cây quyết định và boosting (LightGBM, XGBoost, CatBoost):** chạy trên đặc trưng số như điểm BM25, điểm vector, độ dài câu hỏi. Rất rẻ trên CPU, và LambdaMART là cách xếp hạng học được đã dùng lâu năm trong Lucene, OpenSearch và Vespa.

Với decision model kiểu mới, chi phí chỉ là bước đọc prompt, không có bước viết. Mình đo trên máy ảo 4 vCPU: prompt 64 token mất khoảng 84 ms với model cỡ Qwen3-0.6B và 235 ms với cỡ 1.7B; prompt 128 token mất khoảng 162 ms và 430 ms. Vì vậy dùng loại này cho một quyết định mỗi câu hỏi thì được, còn chấm từng đoạn một thì không: 20 đoạn × 200 token là 4.000 token, mất khoảng 9 giây (0,6B) đến 17 giây (1,7B) theo chính tốc độ đọc prompt đo được [sửa sau audit]. Việc chấm từng đoạn nên để cho reranker, vốn là một model quyết định nhỏ chuyên cho việc đó.

| Điểm quyết định | Model nên dùng | Chi phí trên CPU | Lợi ích | Rủi ro |
| --- | --- | --- | --- | --- |
| Câu hỏi có cần gọi LLM không, hay đoạn trích ở mốc A là đủ | LightGBM trên điểm của reranker, độ chênh giữa đoạn 1 và 2, loại câu hỏi; hoặc decision model 0,6–1,7B đọc câu hỏi | 0,02 ms (LightGBM, tự đo); 85–235 ms (LLM nhỏ, tự đo) | Lớn nhất: mỗi câu không gọi LLM bớt 10–25 giây-nhân | Câu cần tổng hợp bị trả bằng đoạn trích; nên đặt ngưỡng thận trọng |
| Câu hỏi đi đường nào: bộ đệm, tìm thường, hay agent đọc theo mục lục | Như trên, thêm độ giống với câu trong bộ đệm | Như trên | Câu khó mới tốn công đọc nhiều bước | Bộ định tuyến đoán độ khó kém khi gặp loại câu hỏi mới |
| Lọc 200 ứng viên còn 20 trước reranker | LambdaMART trên điểm BM25, điểm vector, vị trí, độ dài, tiêu đề mục | 1,5 ms cho 200 ứng viên, 1 luồng (tự đo) | Reranker chỉ phải chấm 20 thay vì 50: bớt khoảng 60% khâu đắt nhất của phần tìm kiếm | Cần dữ liệu có nhãn để huấn luyện |
| Đã đủ bằng chứng để trả lời chưa, hay nên từ chối | Decision model nhỏ đọc câu hỏi + 3 đoạn đầu, theo kiểu Sufficient Context | 0,5–2 giây trên 4 vCPU vì đầu vào dài | Giảm trả lời bịa | Chỉ nên chạy trên đường có gọi LLM |

Bằng chứng cho từng ý:

- **Định tuyến theo độ khó có ích nhưng không thần kỳ:** [Adaptive-RAG](https://arxiv.org/html/2403.14403v2) dùng bộ phân loại T5-Large 770M, chỉ đúng 54,5%, mà vẫn giảm thời gian từ 8,81 xuống 3,60 lần so với luôn tìm nhiều bước, đổi lại F1 giảm khoảng 2 điểm (tự công bố). Ngược lại, [một nghiên cứu của Fastino Labs](https://arxiv.org/pdf/2610.02762) (2026) thấy sáu bộ định tuyến thương mại không hơn việc chia ngẫu nhiên giữa hai model chọn kỹ. Bài học: huấn luyện trên câu hỏi thật của bạn và luôn so với một luật đơn giản.
- **LambdaMART trước reranker là cách đã được chứng minh:** [Nardini và cộng sự](https://arxiv.org/pdf/2510.16393) ghép LambdaMART với đặc trưng từ vector, nDCG@10 tăng tới 11% trên MS-MARCO mà độ trễ chỉ tăng 4,3%; họ báo bộ xếp hạng trên CPU nhanh hơn cross-encoder trên GPU 7–23 lần (tự công bố).
- **Đổi độ sâu xếp hạng lại theo từng câu chưa chắc có lợi:** [Margin-Gated Cascade Reranking](https://arxiv.org/pdf/2611.38368) giảm khoảng 4,5–5 lần thời gian xếp hạng lại nhờ cấu trúc hai tầng (độ trễ mô phỏng theo mô hình, không phải đo thật) [sửa sau audit], nhưng chọn độ sâu theo từng câu không hơn việc luôn xếp hạng lại 3 đoạn đầu. Nên bắt đầu với độ sâu cố định.
- **Decision Transformer và agent tìm kiếm học bằng RL:** không hợp với mục tiêu dưới 1 giây trên CPU, nên không đưa vào thiết kế.

Ước lượng tác động ở mức vừa (50 câu mỗi giây): nếu bộ định tuyến giữ 40% câu hỏi ở đoạn trích và bộ đệm trả thêm 30%, LLM chỉ còn chạy cho 30% câu thay vì 70%. Số vCPU cho LLM giảm từ khoảng 700–1.750 xuống khoảng 300–750. Đây là ước lượng; tỉ lệ thật phải đo trên lượng câu hỏi thật.

## Các cách tối ưu thêm, xếp theo mức lợi

Thứ tự dựa trên phần thời gian hoặc số nhân CPU mà mỗi cách nhắm vào; con số đi kèm là của nguồn được dẫn, chưa đo trên hệ của bạn.

1. **Không gọi LLM khi đoạn trích là đủ:** bộ định tuyến ở trên. LLM chiếm phần lớn số nhân CPU, nên mỗi điểm phần trăm câu hỏi được giữ lại ở mốc A là lợi lớn nhất.
2. **Tăng tỉ lệ trúng bộ đệm:** chuẩn hóa câu hỏi tiếng Việt (bỏ dấu câu, thống nhất cách gõ dấu), soạn sẵn cặp hỏi đáp cho từng mục, và đưa câu trả lời của LLM trở lại bộ đệm.
3. **Thu nhỏ khâu xếp hạng lại:** LambdaMART lọc còn 20 ứng viên, cắt mỗi đoạn còn khoảng 128–192 token, rồi tinh chỉnh một reranker nhỏ từ reranker lớn trên dữ liệu của bạn.
4. **Dùng runtime đã tối ưu thay cho đồ thị tự dựng:** ONNX Runtime với attention đã gộp, hoặc OpenVINO, chạy bf16 hoặc int8 với AMX. Intel báo nhanh 2,8–7,9 lần với bge-large nhưng so IPEX + BF16 + AMX thế hệ 4 với Xeon thế hệ 2 (tự công bố). [Sửa sau audit: một bản đồ thị int8 đã gộp phép tính đo lại 904 ms cho cùng cấu hình 20 × 256 trên 4 vCPU, nên số 650 ms ở trên không phải "mức bi quan".]
5. **Tăng tốc LLM:** giải mã suy đoán hoặc prompt lookup (2–4 lần, đo chủ yếu trên GPU và với một người dùng), và cắt câu thừa trong prompt bằng XProvence. Cần thử lại độ chính xác, vì một nghiên cứu 6/2026 thấy 35,7% câu trả lời đúng thành sai sau khi nén ngữ cảnh.
6. **Chọn đúng phần cứng và cách chạy:** CPU có AMX (Xeon Sapphire Rapids trở lên) hoặc AVX-512 (EPYC Zen 4, Zen 5); mỗi socket một tiến trình; ghim luồng; giữ model luôn nạp sẵn; gom lô 5–10 ms cho mã hóa và xếp hạng lại.
7. **Dùng chung một model nhỏ cho quyết định và cho trả lời:** cùng một model 1,7B vừa đọc một lượt để định tuyến, vừa viết câu trả lời khi cần, để phần đầu prompt được giữ trong KV cache và đỡ phải nạp hai model.

## Gemini Decision của Google, và LLM chạy tại chỗ hay qua API

“Google Decision” là Gemini Decision của Google: bản 1 ra ngày 11/11/2026 cùng [Gemini Decisions API](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/), bản 2 ra ngày [15/12/2026](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-decision-2/). Model này chỉ dùng được qua API của Google, không có trọng số tải về, nên không chạy trên CPU của bạn. Nó hợp làm bước định tuyến hoặc xếp hạng lại, nếu bạn chấp nhận gửi câu hỏi và đoạn tài liệu sang Google.

| Gemini Decision 2 | Theo Google |
| --- | --- |
| Làm gì | Trả xác suất cho câu hỏi có/không, chọn một trong 2–255 phương án, hoặc chấm theo thang; không viết chữ |
| Đầu vào | Chữ, ảnh, âm thanh, video, PDF; tới 256 nghìn token; hàng trăm câu hỏi trên cùng một đầu vào |
| Giá | 0,10 USD mỗi 1 triệu token đầu vào; 0 USD đầu ra; có bậc miễn phí để thử trong AI Studio |
| Độ trễ | 120–170 ms trọn vòng gọi API (bản 1: 150–250 ms) |
| Ngôn ngữ | Google nói đa ngôn ngữ tốt hơn bản 1 nhưng không liệt kê ngôn ngữ; chưa xác nhận tiếng Việt |
| Ứng dụng Google nêu | Xếp hạng lại tài liệu cho tìm kiếm và RAG; định tuyến câu hỏi; kiểm tra tài liệu dài |

Đặt vào thiết kế này:

- **Định tuyến:** câu hỏi khoảng 50 token, chi phí khoảng 0,005 USD cho 1.000 câu. Nhưng mất 120–170 ms cộng đường mạng từ Việt Nam đến máy chủ Google, trong khi LightGBM chạy tại chỗ mất 0,02 ms. Chỉ nên dùng khi luật định tuyến cần hiểu nghĩa câu hỏi mà đặc trưng số không bắt được.
- **Xếp hạng lại:** gửi 20 đoạn (khoảng 4.200 token) với 20 câu hỏi có/không trong một lần gọi, khoảng 0,42 USD cho 1.000 câu hỏi và 120–170 ms. Thời gian tương đương reranker chạy tại chỗ trên máy 16 nhân nhưng không tốn CPU của bạn. Cần thử chất lượng với tiếng Việt và đo p95 qua mạng trước khi chọn.
- **Nếu bạn muốn cây quyết định của Google chạy trên CPU:** thư viện [Yggdrasil Decision Forests (YDF)](https://ydf.readthedocs.io/) chạy trên CPU, thay được LightGBM; trang của dự án nói dự đoán mất vài micro giây. Mình đo bản 0.17 gọi qua Python mất 0,6 ms mỗi lần, phần lớn là chi phí của Python.

Về LLM viết câu trả lời: mọi số đo và ước lượng ở các phần trên đều giả định LLM chạy tại chỗ trên CPU bằng llama.cpp, không qua API. Gọi API giải quyết bài toán số nhân CPU, nhưng không tự động giải quyết mốc 1 giây.

|  | Tại chỗ: Qwen3-1.7B Q4\_0 trên CPU | API: Gemini 3.5 Flash-Lite | API: Gemini 3.5 Flash |
| --- | --- | --- | --- |
| Chữ đầu tiên | 0,3–4 giây tùy máy và số người dùng | 4,47 giây theo Artificial Analysis (có tính thời gian suy luận; Vercel đo p50 khoảng 0,5 giây) [sửa sau audit], cộng đường mạng | Chưa kiểm |
| Tốc độ viết | 28 token/giây trên 4 vCPU (tự đo) | 323 token/giây | Chưa kiểm |
| Giá (đầu vào / đầu ra, mỗi 1 triệu token) | Không trả theo token | 0,30 / 2,50 USD | 1,50 / 9,00 USD |
| Chi phí cho 1.000 câu (1.000 token vào, 150 token ra) | 2,8–7 vCPU-giờ | khoảng 0,68 USD | khoảng 2,85 USD |
| Dữ liệu | Ở lại máy của bạn | Gửi sang Google; bậc trả phí không dùng để cải thiện sản phẩm, bậc miễn phí thì có | Như Flash-Lite |
| Khi tải tăng | Phải thêm máy | Không cần thêm máy; bị giới hạn theo hạn mức API | Như Flash-Lite |

So sánh giá: LLM tại chỗ trên CPU chỉ rẻ hơn Flash-Lite khi một vCPU-giờ của bạn dưới khoảng 0,10–0,24 USD, và dưới khoảng 0,05–0,12 USD nếu máy chạy ở 50% công suất để giữ p95. Giá vCPU tùy nhà cung cấp nên bạn tự đối chiếu.

Chi phí API mỗi tháng, giả định 30% câu hỏi phải gọi LLM sau bộ đệm và bộ định tuyến:

| Câu hỏi mỗi tháng | Flash-Lite viết câu trả lời | Flash viết câu trả lời | Gemini Decision 2 định tuyến mọi câu | Gemini Decision 2 xếp hạng lại mọi câu |
| --- | --- | --- | --- | --- |
| 100 nghìn | khoảng 20 USD | khoảng 86 USD | khoảng 0,5 USD | khoảng 42 USD |
| 1 triệu | khoảng 204 USD | khoảng 855 USD | khoảng 5 USD | khoảng 420 USD |
| 10 triệu | khoảng 2.040 USD | khoảng 8.550 USD | khoảng 50 USD | khoảng 4.200 USD |

Cách lai mình đề xuất: tìm kiếm, xếp hạng lại và định tuyến chạy tại chỗ để mốc A luôn dưới 0,5 giây và phần lớn dữ liệu không ra ngoài; chỉ những câu cần tổng hợp mới gọi API để viết câu trả lời, stream về sau mốc A. Nếu tài liệu là tài liệu nội bộ không được gửi ra ngoài, phần viết câu trả lời phải chạy tại chỗ, trên CPU như các phần trên hoặc trên GPU riêng.

## Số đo tự chạy

Mình đo trên một máy ảo 4 vCPU Intel Xeon thế hệ Sapphire Rapids (có AVX-512 và AMX), 15 GB RAM, ngày 20/12/2026. Máy ảo không tải được model thật, nên model có cùng kích thước và cấu trúc với model thật nhưng trọng số ngẫu nhiên. Tốc độ chỉ phụ thuộc cấu trúc, nên số đo thời gian dùng được; còn chất lượng thì không đo được bằng cách này.

| Khâu | Cấu hình | Kết quả (p50, 4 luồng) |
| --- | --- | --- |
| Mã hóa câu hỏi 32 token | Cấu trúc 12 lớp × 384 (cỡ e5-small) | int8 8,7 ms; fp32 26 ms |
| Mã hóa câu hỏi 32 token | 12 lớp × 768 (cỡ e5-base) | int8 21,9 ms; fp32 105 ms |
| Mã hóa câu hỏi 32 token | 24 lớp × 1.024 (cỡ bge-m3) | int8 23,7 ms; fp32 79 ms |
| Xếp hạng lại 20 đoạn × 256 token | 12 lớp × 768 (cỡ jina-reranker-v2) | int8 653 ms |
| Xếp hạng lại 20 đoạn × 256 token | 24 lớp × 1.024 (cỡ bge-reranker-v2-m3) | int8 1.669 ms; 50 đoạn 4.423 ms |
| LLM đọc prompt | Qwen3-0.6B Q4\_0, llama.cpp | 719 / 522 / 431 token mỗi giây với prompt 256 / 1.024 / 2.048 token |
| LLM viết | Qwen3-0.6B Q4\_0 | 68,6 token mỗi giây |
| LLM đọc prompt | Qwen3-1.7B Q4\_0 | 292 / 256 / 228 token mỗi giây |
| LLM viết | Qwen3-1.7B Q4\_0 | 28,1 token mỗi giây |
| BM25, lấy 100 kết quả | bm25s, 300 nghìn đoạn giả lập × 120 âm tiết, 1 luồng | 4,3 ms; p95 6,2 ms |
| Vector nhị phân, quét toàn bộ | faiss, 1 triệu × 1.024 bit, lấy 200 rồi chấm lại int8 | 12,7 ms; 128 MB RAM |
| HNSW int8 | usearch, 300 nghìn × 1.024 chiều, lấy 100 | 1,0 ms; dựng chỉ mục 87 giây; 659 MB |

Giới hạn cần biết:

- **Encoder được dựng tay trên ONNX, chưa gộp phép tính attention:** nên số xếp hạng lại ở đây là mức bi quan. Model thật chạy qua Optimum, OpenVINO hoặc ONNX Runtime đã tối ưu sẽ nhanh hơn. [Sửa sau audit: sai với int8 VNNI; bản đã gộp phép tính đo 904 ms cùng cỡ; chỉ AMX bf16 nhanh hơn khoảng 1,5 lần.]
- **Máy 4 vCPU là máy nhỏ:** máy chủ 32–128 nhân đọc prompt nhanh hơn nhiều, nhưng tốc độ viết của một người dùng gần như không tăng sau khoảng 16 luồng.
- **Dữ liệu tìm kiếm là giả lập:** số đo chỉ nói về độ trễ, không nói về độ chính xác.

## Bắt đầu từ đâu

Sáu bước dưới đây đi từ việc rẻ nhất; mỗi bước có một con số để biết đã đạt hay chưa.

1. **Chốt quy mô và mốc thời gian:** số tài liệu, số câu hỏi mỗi giây lúc cao điểm, và “dưới 1 giây” là mốc A, B hay C. Bước này quyết định có cần GPU cho LLM hay không.
2. **Bộ đánh giá 100–200 câu hỏi thật:** ghi cả đoạn đúng lẫn câu trả lời đúng, như hai tài liệu trước đã đề nghị. Mọi lựa chọn model phía sau so trên bộ này.
3. **Dựng mốc A trên một máy:** BM25 âm tiết + cặp âm tiết, bge-m3 hoặc multilingual-e5-large-instruct int8, gộp RRF, xếp hạng lại 20 đoạn. Đạt khi recall@20 đủ cao trên bộ đánh giá và p95 dưới 400 ms.
4. **Đo reranker trên đúng máy sẽ thuê:** so jina-reranker-v2-base, bge-reranker-v2-m3 và Vietnamese\_Reranker ở 10, 20, 30 đoạn, bản int8 và bf16 với AMX. Chọn bản tốt nhất vừa 250 ms.
5. **Thêm LLM stream phía sau:** Qwen3-1.7B, Qwen3-4B và Vi-Qwen2-3B-RAG ở Q4\_0 trên llama.cpp, prompt 3–5 đoạn. Đo thời gian ra chữ đầu ở 1, 8 và 32 người dùng cùng lúc, và độ đúng câu trả lời trên bộ đánh giá.
6. **Thêm bộ đệm và cặp hỏi đáp soạn sẵn:** đo tỉ lệ câu hỏi được trả từ bộ đệm sau một tuần dùng thật; tỉ lệ này quyết định số máy LLM ở bảng mở rộng.

Câu hỏi còn mở: loại tài liệu chính, số câu hỏi mỗi giây dự kiến, và điều kiện “chỉ CPU” là do chi phí hay do quy định về hạ tầng.

## Nguồn và độ tin cậy

Phần lớn số đo độ trễ trên CPU do chính nhà làm (Intel, Qdrant, Vespa, AMD) công bố, trên phần cứng khác nhau. Chưa có số đo công khai nào về độ trễ trên CPU cho bge-m3, bge-reranker-v2-m3, Qwen3-Reranker hay các model của AITeamVN; cũng chưa có số đo trên CPU cho TurboRAG, CacheBlend hay prompt lookup.

- [VN-MTEB](https://arxiv.org/html/2507.21500v1) (7/2025): điểm embedding tiếng Việt, đo độc lập
- [AITeamVN Vietnamese\_Embedding](https://huggingface.co/AITeamVN/Vietnamese_Embedding), [Vietnamese\_Reranker](https://huggingface.co/AITeamVN/Vietnamese_Reranker), [Vi-Qwen2-3B-RAG](https://huggingface.co/AITeamVN/Vi-Qwen2-3B-RAG): tự công bố
- [BGE-M3](https://arxiv.org/html/2402.03216v4): tự công bố
- [Qwen3 Technical Report](https://arxiv.org/pdf/2505.09388): điểm tiếng Việt theo cỡ model, tự công bố
- [Intel: fast embedding trên Xeon](https://huggingface.co/blog/intel-fast-embedding) (3/2024): nhà làm
- [Int8 trên XLM-RoBERTa, Ice Lake và Granite Rapids](https://arxiv.org/pdf/2608.18182) (8/2026): học thuật
- [Qdrant: reranker trên CPU](https://qdrant.tech/blog/oxidizing-cross-encoders) (9/2026) và [hướng dẫn lượng tử hóa vector](https://qdrant.tech/articles/vector-quantization-guide) (11/2026): nhà làm
- [Vespa: xếp hạng lại bằng cross-encoder](https://vespa-engine.github.io/pyvespa/examples/cross-encoders-for-global-reranking.html) và [mở rộng xếp hạng](https://learn.vespa.ai/reranking-ltr/performance-scaling): nhà làm
- [LIRK-Bench](https://arxiv.org/pdf/2612.13986) (12/2026) [sửa sau audit]: học thuật
- [bm25s](https://arxiv.org/pdf/2407.03618) (7/2024): tự công bố
- [Tantivy so với Lucene](https://jpountz.github.io/2025/04/12/why-is-Tantivy-faster-than-Lucene.html) (4/2025): kỹ sư Lucene
- [RDRsegmenter](https://ar5iv.arxiv.org/html/1709.06307): tự công bố
- [FAISS: bộ nhớ từng loại chỉ mục](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes)
- [DiskANN](https://www.microsoft.com/en-us/research/publication/diskann) (2019): tự công bố
- [ScyllaDB: 10 triệu vector với VectorDBBench](https://www.scylladb.com/2026/05/01/vector-search-10m-benchmark) (5/2026): nhà làm
- [AWS ElastiCache: thử bộ đệm ngữ nghĩa](https://docs.aws.amazon.com/de_de/AmazonElastiCache/latest/dg/semantic-caching-benchmarks.html): nhà làm, phát lại
- [SGLang trên Xeon 6](https://www.lmsys.org/blog/2025-07-14-intel-xeon-optimization) (7/2025): Intel và LMSYS
- [Lenovo: RAG trên Intel](https://lenovopress.lenovo.com/lp2322-standard-retrieval-augmented-generation-on-intel-from-search-to-answers) (11/2025) và [LLM trên Xeon 6](https://lenovopress.lenovo.com/lp2463-power-efficient-llm-inference-with-intel-xeon-6-processors) (7/2026): đối tác Intel; báo cáo đầu có bảng tự mâu thuẫn
- [Qwen3-0.6B trên EPYC 7642 theo số luồng](https://agentspulse.github.io/tutorials/qwen3-0-6b-cpu-benchmark/) (11/2026): độc lập
- [llama.cpp trên AMD EPYC](https://www.amd.com/en/developer/resources/technical-articles/2026/llama-cpp-on-amd-epyc.html) (8/2026): nhà làm
- [DFlash: giải mã suy đoán trên CPU](https://towardsdatascience.com/speculative-decoding-on-cpus-nearly-4x-faster-token-generation-with-dflash/) (8/2026): tác giả Intel
- [Prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding): đo trên GPU
- [TurboRAG](https://aclanthology.org/2025.emnlp-main.334) (EMNLP 2025) và [CacheBlend](https://arxiv.org/abs/2405.16444v2): đo trên GPU
- [IPEX ngừng hỗ trợ](https://pytorch-extension.intel.com/) và [IPEX-LLM đã lưu trữ](https://github.com/intel/ipex-llm)

Nguồn cho phần model quyết định và API:

- [Gemini Decision 2](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-decision-2/) (15/12/2026) và [Gemini Decisions API](https://blog.google/innovation-and-ai/technology/developers-tools/gemini-decisions-api/) (11/11/2026): Google tự công bố
- [Bảng giá Gemini API](https://ai.google.dev/gemini-api/docs/pricing): giá Gemini 3.5 Flash và cách dùng dữ liệu theo bậc
- [Artificial Analysis: Gemini 3.5 Flash-Lite](https://artificialanalysis.ai/models/gemini-3-5-flash-lite): giá, thời gian ra chữ đầu và tốc độ viết, đo độc lập
- [Yggdrasil Decision Forests](https://ydf.readthedocs.io/)
- [Large Decision Models](https://arxiv.org/pdf/2610.15501), [vLLM Semantic Router](https://arxiv.org/html/2603.04444), [Dynamic LLM Routers are Often Misguided](https://arxiv.org/pdf/2610.02762), [Adaptive-RAG](https://arxiv.org/html/2403.14403v2), [LambdaMART kết hợp vector](https://arxiv.org/pdf/2510.16393), [Margin-Gated Cascade Reranking](https://arxiv.org/pdf/2611.38368)

Số đo tự chạy dùng llama.cpp bản dựng từ mã nguồn ngày 20/12/2026, ONNX Runtime 1.29, faiss 1.16, usearch 2.26, bm25s và LightGBM 4.7.
