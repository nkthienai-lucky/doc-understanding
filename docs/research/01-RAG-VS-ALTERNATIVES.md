# R01 — RAG và các hướng thay thế cho dự án đọc hiểu tài liệu

- **Ngày nghiên cứu:** `2026-12-20`
- **Loại tài liệu:** Pre-Code Research (ghi chú nghiên cứu trước khi viết code, **không phải** số đo của repo này)
- **Bản gốc:** Claude Doc "RAG và các hướng thay thế cho dự án đọc hiểu tài liệu" (bản này là bản chuẩn hóa đưa vào repo; khi hai bản lệch nhau, bản trong repo được cập nhật qua PR)
- **Liên quan:** [R02 — Nghiên cứu cải thiện RAG](./02-RAG-IMPROVEMENT-PAPERS.md) · [R03 — Kiến trúc CPU dưới 1 giây](./03-CPU-SUB-SECOND-ARCHITECTURE.md) · [ADR-001](../adr/ADR-001-hybrid-rag-baseline-and-question-router.md)

---

## Tóm tắt

Câu "RAG không hiểu thế giới, còn … thì có" gần như chắc chắn nói về **world model** (mô hình thế giới) của Yann LeCun. Đó là hướng nghiên cứu cho video, robot và vật lý, chưa có sản phẩm nào đọc tài liệu văn bản. Với một dự án đọc hiểu tài liệu năm 2026, lựa chọn tốt nhất là **RAG cải tiến làm nền**, thêm **một agent biết tự đọc theo mục lục**, và **chỉ thêm đồ thị tri thức khi có nhu cầu thật**.

## 1. Câu nói ấy là về world model

LeCun lập luận rằng LLM chỉ học từ văn bản nên không có mô hình về cách thế giới vận hành, vì thế không tự lập kế hoạch hay đoán được hệ quả của hành động. Kiến trúc ông đề xuất là **JEPA**: học biểu diễn trừu tượng từ video và dự đoán trong không gian đó, thay vì sinh ra từng chữ.

- **AMI Labs:** công ty của LeCun, gọi được 1,03 tỷ USD vốn hạt giống (công bố 9/3/2026), trụ sở Paris. Công ty nói rõ là tập trung nghiên cứu nền tảng, chưa tính chuyện doanh thu; ứng dụng thương mại có thể mất nhiều năm.
- **Ứng dụng nhắm tới:** y tế (đối tác đầu tiên là Nabla), điều khiển nhà máy, robot, kính thông minh, xe tự lái. Không có sản phẩm hay API nào cho văn bản hoặc tài liệu.
- **VL-JEPA (12/2025, ICLR 2026):** JEPA cho thị giác và ngôn ngữ, mới thử trên video và hỏi đáp về hình ảnh, chưa có kết quả trên tài liệu văn bản.

"Hiểu thế giới" ở đây nghĩa là hiểu vật lý, nhân quả và dự đoán điều gì xảy ra tiếp theo. Đọc hiểu tài liệu cần thứ khác: tìm đúng đoạn, nối thông tin ở nhiều chỗ, suy luận trên chữ và trích dẫn được nguồn. Vì vậy world model **chưa phải** thứ thay RAG cho dự án này.

RAG cũng không phải phần "hiểu": RAG chỉ là bước tìm đoạn liên quan rồi đưa cho LLM, LLM mới là phần đọc và suy luận. Điểm yếu thật của RAG đơn giản là: cắt tài liệu thành đoạn nhỏ làm mất ngữ cảnh, khó trả lời câu hỏi cần nhìn toàn bộ tài liệu, và khó với câu hỏi nhiều bước.

Ba hướng hay được quảng cáo là "hiểu hơn RAG": GraphRAG (đồ thị tri thức), đọc theo mục lục kiểu PageIndex ("đọc như người"), và nạp cả tài liệu vào ngữ cảnh dài.

## 2. So sánh RAG với các hướng thay thế

Xếp theo mức sẵn sàng dùng cho dự án, tính đến 12/2026. Chi phí là so tương đối giữa các hướng.

| Hướng | Mạnh ở đâu | Yếu ở đâu | Độ chín | Chi phí |
|---|---|---|---|---|
| RAG cơ bản (tìm theo vector) | Nhanh, rẻ, mở rộng tới hàng triệu trang, trích dẫn được | Đoạn cắt rời mất ngữ cảnh; kém với câu hỏi tổng hợp và nhiều bước | Rất chín | Thấp |
| RAG cải tiến (lai từ khóa + vector, gắn ngữ cảnh cho đoạn, xếp hạng lại) | Anthropic đo số lần tìm trượt giảm 49%, và 67% khi thêm xếp hạng lại (9/2024) | Vẫn dựa trên đoạn cắt; cần tinh chỉnh | Chín | Thấp; gắn ngữ cảnh khoảng 1 USD / 1 triệu token tài liệu, trả một lần |
| Đọc theo mục lục bằng agent (PageIndex, agent tự tìm và mở từng mục) | Đi theo cấu trúc tài liệu; dễ truy vết; một nghiên cứu 5/2026 thấy tìm kiểu grep chính xác hơn tìm vector trong agent | Chậm hơn, tốn token mỗi câu, cần model mạnh; con số 98,7% FinanceBench của PageIndex là tự công bố | Đang lên nhanh | Trung bình đến cao mỗi câu |
| Ngữ cảnh dài (nạp nguyên tài liệu) | Đơn giản, model thấy toàn bộ; một nghiên cứu 12/2024: đúng 56,3% so với 49% của RAG | Chất lượng giảm khi đầu vào dài (Chroma thử 18 model, 7/2025); giới hạn cửa sổ | Chín với kho dưới khoảng 200 nghìn token (~500 trang) | Cao mỗi câu; prompt caching giảm tới 90% |
| GraphRAG và đồ thị tri thức | Tốt hơn ở câu nhiều bước, so sánh, thời gian, tóm tắt toàn kho | Dựng đồ thị tốn kém; thua RAG ở câu một bước và câu chi tiết; GraphRAG-Bench (2025–2026) thấy thường thua RAG trên nhiều tác vụ thực tế | Trung bình | Cao; LazyGraphRAG hạ chi phí lập chỉ mục còn ~0,1% |
| Bộ nhớ kiểu HippoRAG 2 (ICML 2025) | Liên kết thông tin tốt hơn RAG thường ~7%, không mất điểm ở câu dữ kiện | Còn ở mức nghiên cứu, ít công cụ sản phẩm | Thấp đến trung bình | Trung bình |
| Fine-tune / huấn luyện thêm trên tài liệu | Quen thuật ngữ và văn phong lĩnh vực | Học dữ kiện mới kém hơn RAG (12/2023); đổi tài liệu phải huấn luyện lại; không trích dẫn được | Chín cho văn phong, kém cho kiến thức | Cao |
| World model (JEPA) | Nhắm tới hiểu vật lý và nhân quả | Chưa có cho văn bản hay tài liệu | Nghiên cứu | Chưa áp dụng được |

Điểm chung của các nghiên cứu: **không hướng nào thắng ở mọi loại câu hỏi.** Một nghiên cứu so RAG với GraphRAG (2/2025, sửa 10/2025) thấy ghép bằng chứng từ cả hai tốt hơn từng cái, có chỗ cao hơn ~6 điểm.

## 3. Kiến trúc đề xuất (mức khái niệm)

Hệ lai: RAG cải tiến làm nền, một bộ định tuyến chọn cách đọc theo loại câu hỏi, đồ thị tri thức chỉ thêm sau khi đánh giá cho thấy cần.

1. **Phân tích tài liệu:** PDF và bản scan thành văn bản có cấu trúc, giữ mục, bảng và số trang. Bắt đầu với Docling (mã nguồn mở, Thoughtworks xếp "nên thử" 4/2026) hoặc dịch vụ trả phí (LlamaParse, Azure Document Intelligence). Một nghiên cứu 5/2025 thấy OCR tổng quát tốt hơn tìm thẳng bằng ảnh trang, nên chỉ thêm tìm bằng ảnh (ColPali, ColQwen) khi tài liệu nhiều biểu đồ.
2. **Hai lớp chỉ mục:** cây mục lục cho mỗi tài liệu (kiểu PageIndex) và chỉ mục lai từ khóa + vector, có gắn ngữ cảnh cho đoạn và xếp hạng lại. Với tiếng Việt, thử embedding đa ngôn ngữ (bge-m3, multilingual-e5) trên chính dữ liệu thật.
3. **Bộ định tuyến câu hỏi:**
   - Kho nhỏ (dưới ~200 nghìn token): nạp thẳng vào ngữ cảnh, dùng prompt caching.
   - Câu tra cứu một chi tiết: RAG lai.
   - Câu tổng hợp hoặc nhiều bước: agent đọc theo cây mục lục, tìm nhiều vòng.
   - Câu về quan hệ xuyên nhiều tài liệu: thêm GraphRAG/LightRAG ở giai đoạn sau.
4. **Agent trả lời:** LLM có công cụ tìm kiếm, mở mục, đọc trang. Bắt buộc trích dẫn trang hoặc đoạn, nói rõ khi không tìm thấy thay vì đoán.
5. **Đánh giá:** 100–200 câu hỏi thật, chia theo loại (một bước, nhiều bước, tổng hợp, bảng và số liệu). Đo bằng Ragas hoặc tương tự, ở đúng độ dài tài liệu thật (điểm "kim đáy bể" thường cao hơn thực tế).

Công cụ gợi ý (cần thử nhanh trước khi chốt): LlamaIndex hoặc LangGraph cho luồng agent; Qdrant, pgvector hoặc Elasticsearch cho chỉ mục; bge-reranker hoặc Cohere Rerank; PageIndex (MIT) cho cây mục lục; Microsoft GraphRAG hoặc LightRAG khi cần đồ thị.

Thứ tự làm: (1) phân tích tài liệu, RAG lai và bộ đánh giá → (2) agent đọc theo mục lục và bộ định tuyến → (3) đồ thị, chỉ khi đánh giá cho thấy câu nhiều bước còn yếu.

> **Ghi chú repo:** thiết kế ở mức khái niệm này được cụ thể hóa cho ràng buộc CPU dưới 1 giây tại [R03](./03-CPU-SUB-SECOND-ARCHITECTURE.md) và [docs/02-ARCHITECTURE.md](../02-ARCHITECTURE.md). Trên CPU, agent đọc nhiều vòng và ngữ cảnh dài **không** nằm trên đường hỏi dưới 1 giây; xem [ADR-002](../adr/ADR-002-heavy-work-at-ingest-time-two-beat-response.md).

## 4. Câu hỏi còn mở

Loại tài liệu (hợp đồng, báo cáo tài chính, tài liệu kỹ thuật, giáo trình), ngôn ngữ chính, và số trang của kho sẽ quyết định nên nghiêng về hướng nào. Theo dõi tại [STATUS.md §3](../../STATUS.md#3-câu-hỏi-mở-chặn-m1).

## 5. Nguồn

- MIT Technology Review, phỏng vấn Yann LeCun về AMI Labs (22/1/2026)
- TechCrunch, AMI Labs gọi vốn 1,03 tỷ USD (9/3/2026)
- VL-JEPA: Joint Embedding Predictive Architecture for Vision-language (12/2025, ICLR 2026)
- RAG vs. GraphRAG: A Systematic Evaluation and Key Insights (2/2025, sửa 10/2025)
- When to use Graphs in RAG, GraphRAG-Bench (6/2025, sửa 2/2026)
- Microsoft Research, LazyGraphRAG (11/2024, cập nhật 6/2025)
- Long Context vs. RAG for LLMs: An Evaluation and Revisits (12/2024)
- Chroma, Context Rot (14/7/2025)
- Is Grep All You Need? How Agent Harnesses Reshape Agentic Search (5/2026)
- PageIndex, kho mã của VectifyAI (số liệu do nhà làm tự công bố)
- Anthropic, Introducing Contextual Retrieval (19/9/2024)
- From RAG to Memory: Non-Parametric Continual Learning for LLMs, HippoRAG 2 (ICML 2025)
- Fine-Tuning or Retrieval? Comparing Knowledge Injection in LLMs (12/2023)
- Lost in OCR Translation? Vision-Based Approaches to Robust Document Retrieval (5/2025)
- Thoughtworks Technology Radar, mục Docling (4/2026)
