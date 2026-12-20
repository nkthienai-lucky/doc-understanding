# R02 — Các nghiên cứu mạnh nhất về cải thiện RAG (2025–2026)

- **Ngày nghiên cứu:** `2026-12-20` (số liệu đối chiếu đến ngày này)
- **Loại tài liệu:** Pre-Code Research (ghi chú nghiên cứu trước khi viết code, **không phải** số đo của repo này; số trong đây **không** được chép vào Benchmark Ledger của [STATUS.md](../../STATUS.md))
- **Bản gốc:** Claude Doc "Các nghiên cứu mạnh nhất về cải thiện RAG (2025–2026)" (bản này là bản chuẩn hóa đưa vào repo; khi hai bản lệch nhau, bản trong repo được cập nhật qua PR)
- **Liên quan:** [R01](./01-RAG-VS-ALTERNATIVES.md) · [R03](./03-CPU-SUB-SECOND-ARCHITECTURE.md) · [docs/03 — Đánh giá](../03-EVALUATION-AND-BENCHMARKS.md)

---

Với dự án đọc hiểu tài liệu, những cải tiến RAG có bằng chứng tốt nhất đến 12/2026 không phải là một mô hình thần kỳ, mà là năm việc cộng lại: phân tích PDF thật tốt, tìm lai từ khóa + vector có bước xếp hạng lại, giữ thêm ảnh trang cho biểu đồ, để agent tự đọc tài liệu dài theo từng bước, và dạy hệ thống trích dẫn hoặc từ chối khi thiếu bằng chứng. Đồ thị tri thức và agent huấn luyện bằng RL chỉ đáng làm sau, khi đã đo được chỗ yếu.

Tài liệu này nối tiếp bản [R01 — RAG và các hướng thay thế](./01-RAG-VS-ALTERNATIVES.md): bản trước chọn kiến trúc, bản này chỉ ra các bài nghiên cứu cụ thể để làm từng phần. Hầu hết con số dưới đây do chính nhóm tác giả công bố; chỗ nào có kiểm chứng độc lập hoặc kiểm chứng cho kết quả thấp hơn thì ghi rõ. Chưa bài nào trong danh sách chính được đánh giá trên tài liệu tiếng Việt, trừ các mục ở phần tiếng Việt.

## Xếp hạng theo mức hữu ích cho dự án

Xếp theo câu hỏi: nếu chỉ được đọc 15 bài để dựng hệ đọc hiểu tài liệu thì đọc gì. Bài mạnh trên benchmark web nhưng khó áp dụng cho PDF bị xếp thấp hơn.

| # | Bài | Nhóm | Kết quả chính (tự công bố, trừ khi ghi khác) | Mã nguồn | Vì sao hữu ích |
| --- | --- | --- | --- | --- | --- |
| 1 | [ViDoRe V3](https://arxiv.org/html/2601.08620v2) (ACL 2026) | Benchmark tìm trong PDF doanh nghiệp | Xếp hạng lại bằng văn bản cộng thêm 13,2 điểm nDCG@10; ghép ảnh trang + chữ tốt nhất ở câu hỏi khó (54,7%) | Dữ liệu mở | Bằng chứng độc lập nhất về cách dựng hệ tìm trong PDF |
| 2 | [PaddleOCR-VL-1.8](https://arxiv.org/pdf/2612.04209) (12/2026) và [MinerU2.5-Pro](https://arxiv.org/pdf/2604.04771) | Phân tích tài liệu | OmniDocBench v1.6: 97,44 và 95,69, vượt Gemini 3 Pro (92,85) | Có; PaddleOCR-VL giấy phép Apache-2.0 | Bản scan và bảng biểu được chuyển đúng là nền của mọi bước sau |
| 3 | [SCOUT](https://arxiv.org/html/2605.04496v1) (ICML 2026, theo bài báo) | Agent đọc tài liệu dài | LooGLE-v2 78,7% với 29,7 nghìn token, so với nạp cả tài liệu vào Gemini 3 Pro 68,5% với 274 nghìn token | Chưa thấy | Làm bài bản ý tưởng “đọc như người” của PageIndex, rẻ hơn 8 lần |
| 4 | [DocDancer](https://arxiv.org/html/2601.05163v1) (1/2026) | Agent hỏi đáp PDF | MMLongBench-Doc 54,4 với model mở 30B; 57,0 với GPT-5.2 | Hứa công bố | Làm đúng bài toán PDF dài có hình và bảng |
| 5 | [Qwen3 Embedding và Reranker](https://arxiv.org/html/2506.05176v3) (6/2025) | Embedding và xếp hạng lại | MMTEB 70,58 (8B); reranker MMTEB-R 72,94 (8B) | Có, Apache-2.0 | Bộ mặc định mở, đa ngôn ngữ, nền cho nhiều model 2026 |
| 6 | [Vietnamese\_Embedding](https://huggingface.co/AITeamVN/Vietnamese_Embedding) và [DRiLL, VLSP 2025](https://preview.aclanthology.org/anlp-naacl/2025.vlsp-1.20.pdf) | Tìm kiếm tiếng Việt | Zalo Legal: Acc@1 0,727 so với 0,568 của bge-m3; DRiLL F2 0,706 so với 0,498 | Có, Apache-2.0 | Công thức tiếng Việt dùng được ngay |
| 7 | [Sufficient Context](https://proceedings.iclr.cc/paper_files/paper/2025/hash/33dffa2e3d2ab74a783d1a8c292f66d9-Abstract-Conference.html) (ICLR 2025) và [Trust-Align](https://arxiv.org/html/2409.11242v4) (ICLR 2025, Oral) | Tự kiểm và từ chối đúng lúc | Tỉ lệ đúng trong số câu đã trả lời tăng 2–10%; Trust-Align thắng 26/27 cấu hình | Trust-Align có mã | Hợp đồng và báo cáo cần “không tìm thấy” hơn là trả lời bịa |
| 8 | [LongCite](https://aclanthology.org/2025.findings-acl.264) (ACL 2025 Findings) | Trích dẫn từng câu | Có dữ liệu 45 nghìn mẫu và model 8B/9B; chưa kiểm được số liệu | Có | Trả lời kèm đúng câu nguồn trong tài liệu dài |
| 9 | [LIMIT](https://arxiv.org/html/2508.21038v2) (ICLR 2026, Google DeepMind) | Giới hạn của tìm bằng vector | Embedding hàng đầu đạt dưới 20% recall@100; BM25 gần như hoàn hảo | Có | Lý do lý thuyết để luôn giữ tìm theo từ khóa |
| 10 | [Provence](https://arxiv.org/html/2501.16214v1) (ICLR 2025) và [XProvence](https://arxiv.org/abs/2601.18886) (1/2026) | Cắt bớt ngữ cảnh | Bỏ 50–80% câu thừa, gần như không mất điểm; XProvence hỗ trợ hơn 100 ngôn ngữ | Có model | Giảm token và nhiễu; cần thử lại trên dữ liệu thật |
| 11 | [Nemotron ColEmbed V2](https://arxiv.org/abs/2602.03992) (2/2026) | Tìm theo ảnh trang | Hạng 1 ViDoRe V3, nDCG@10 63,42 | Có model; giấy phép chưa kiểm | Cho trang nhiều biểu đồ, hình |
| 12 | [MoLoRAG](https://arxiv.org/html/2509.07666v1) (9/2025) | Chọn trang theo đồ thị | MMLongBench-Doc từ 32,77 lên 41,01 (model 7B) | Có | Tìm trang cần cho suy luận, không chỉ trang giống câu hỏi |
| 13 | [LinearRAG](https://arxiv.org/html/2510.10114v1) (ICLR 2026) | GraphRAG giá rẻ | 2Wiki 63,7 so với HippoRAG 2 55,0; lập chỉ mục không tốn token LLM | Có | Nếu cần đồ thị, đây là bản rẻ nhất để thử |
| 14 | [Recursive Language Models](https://arxiv.org/abs/2512.24601) (NeurIPS 2026) và [MemAgent](https://iclr.cc/virtual/2026/oral/10007826) (ICLR 2026, Oral) | Đọc tài liệu cực dài | RLM xử lý đầu vào dài gấp khoảng 100 lần cửa sổ ngữ cảnh; MemAgent giữ trên 95% ở 512 nghìn token | RLM có mã | Cho kho hàng nghìn trang hoặc bộ hồ sơ nhiều tài liệu |
| 15 | [s3](https://aclanthology.org/2025.emnlp-main.1095) (EMNLP 2025) | Agent tìm kiếm huấn luyện bằng RL | 2,4 nghìn mẫu huấn luyện thắng các bản dùng nhiều hơn 70 lần | Có | Khi cần tự huấn luyện bộ tìm mà vẫn giữ LLM trả lời đóng |

## Chi tiết theo nhóm phương pháp

Mỗi dòng: bài, nơi đăng và thời gian, bài làm gì, kết quả chính, mã nguồn, mức liên quan đến đọc hiểu tài liệu (cao, vừa, thấp).

### Phân tích tài liệu và tìm theo ảnh trang

Kết luận của nhóm này: với trang chủ yếu là chữ, OCR tốt cộng tìm theo từ khóa gần bằng tìm theo ảnh; với trang nhiều biểu đồ, tìm theo ảnh vẫn hơn rõ.

- [PaddleOCR-VL-1.8](https://arxiv.org/pdf/2612.04209) (Baidu, 3/12/2026): model bố cục kèm VLM 0,9B, xuất Markdown hoặc JSON, 4,34 trang mỗi giây trên một A100. OmniDocBench v1.6 đạt 97,44; MDPBench 17 ngôn ngữ đạt 91,02. Apache-2.0. Tiếng Việt có trong MDPBench, đạt 88,15 (model khác tốt nhất 91,15) [sửa sau audit 2026-12-20]; phần VLM vẫn cần GPU NVIDIA. Liên quan: cao.
- [MinerU2.5-Pro](https://arxiv.org/pdf/2604.04771) (Shanghai AI Lab, 4/2026; bản 2.5 ở ACL 2026 Industry): model 1,2B, xếp bố cục ở độ phân giải thấp rồi đọc từng vùng ở độ phân giải cao. OmniDocBench v1.6 đạt 95,69, so với GPT-5.2 86,52. Liên quan: cao.
- [Retrieval or Representation?](https://arxiv.org/html/2603.04238) (3/2026): trên VisR-Bench 15 ngôn ngữ, chỉ cần OCR tốt hơn và tiền xử lý theo ngôn ngữ, BM25 tăng từ 73,88% lên 82,78% Top-5, sát ColQwen2 (84,36%). Ở trang nhiều hình, ColQwen2 vẫn hơn hẳn: 95,64% so với 77,24%. Liên quan: cao, vì đây đúng là câu hỏi có nên làm OCR hay không.
- [Nemotron ColEmbed V2](https://arxiv.org/abs/2602.03992) (NVIDIA, 2/2026): bộ tìm ảnh trang kiểu late interaction 3B, 4B, 8B (bản 3B dựng trên Eagle 2 / Llama-3.2-3B, không phải Qwen3-VL) [sửa sau audit]. Hạng 1 ViDoRe V3 với nDCG@10 63,42. Có model; giấy phép chưa kiểm. Liên quan: cao cho trang nhiều hình, nhưng tốn chỗ lưu vì mỗi trang nhiều vector.
- [jina-embeddings-v4](https://arxiv.org/abs/2506.18902) (6/2025): một model 3,8B cho cả chữ và ảnh trang. Trong ViDoRe V3, ghép bản tìm chữ của Jina-v4 với reranker zerank-2 là cách tốt nhất (63,6). Giấy phép Qwen Research, có thể không được dùng thương mại. Liên quan: vừa.
- [MoLoRAG](https://arxiv.org/html/2509.07666v1) (9/2025, có thể là EMNLP 2025): dựng đồ thị giữa các trang, cho một VLM nhỏ đi theo đồ thị để chọn trang cần cho suy luận. MMLongBench-Doc từ 32,77 lên 41,01 với Qwen2.5-VL-7B. [Mã nguồn](https://github.com/WxxShirley/MoLoRAG). Liên quan: cao cho PDF nhiều trang.
- [VisRAG 2.0](https://arxiv.org/html/2510.09733v1) (10/2025) và [VISOR](https://arxiv.org/pdf/2604.09508) (ACM MM 2026): dạy VLM ghi lại bằng chứng từ từng trang rồi mới suy luận, huấn luyện bằng RL. VisRAG 2.0 đạt trung bình 75,01% so với 55,50% của model gốc trên 5 bộ hỏi đáp hình ảnh. VISOR chỉ đạt 28,45 trên MMLongBench-Doc. Cả hai có mã. Liên quan: vừa.

### Tìm kiếm, embedding và xếp hạng lại

- [Qwen3 Embedding và Reranker](https://arxiv.org/html/2506.05176v3) (6/2025): embedding và reranker 0,6B, 4B, 8B. Bản 8B đạt MMTEB 70,58; reranker 4B đạt MMTEB-R 72,74. Apache-2.0. Liên quan: cao.
- [LIMIT](https://arxiv.org/html/2508.21038v2) (ICLR 2026): chứng minh số chiều của một vector giới hạn những tập tài liệu mà nó có thể trả về. Trên bộ LIMIT, embedding hàng đầu dưới 20% recall@100, còn BM25 gần như hoàn hảo. Liên quan: cao, như một bài học thiết kế.
- [Late Chunking](https://arxiv.org/abs/2409.04701v3) (Jina, bản 7/2025): mã hóa cả tài liệu trước rồi mới chia đoạn, không cần huấn luyện. Một nghiên cứu khác ([Reconstructing Context](https://arxiv.org/abs/2504.19754)) thấy cách gắn ngữ cảnh kiểu Anthropic giữ nghĩa tốt hơn nhưng tốn hơn. Một so sánh 5/2026 ([Chunking Methods on RAG](https://www.alphaxiv.org/abs/2606.00881)) thấy chia đoạn đơn giản theo độ dài hoặc theo đệ quy vẫn ngang các cách chia bằng LLM. Liên quan: vừa.
- [ReasonRank](https://arxiv.org/pdf/2508.07050v2) (ACL 2026), [Rank1](https://arxiv.org/abs/2502.18418) (2/2025), [ReasonEmbed](https://aclanthology.org/2026.acl-long.54/) (ACL 2026): reranker và embedding biết suy luận. ReasonRank tự báo 40,6 trên BRIGHT ở một cấu hình cửa sổ trượt đặc biệt; bảng chính của bài ghi 38,03. Bản tái lập độc lập [ở SIGIR 2026](https://arxiv.org/html/2509.02558v2) đo được 38,0 khi bộ tìm vòng đầu mạnh, và 30,3 với bộ tìm yếu hơn [sửa sau audit]; dùng thẳng gpt-oss-120b làm reranker còn đạt 40,3. ReasonEmbed được tái lập khớp (36,9 so với 37,1 của bản 4B) [sửa sau audit]. Liên quan: vừa, hữu ích cho câu hỏi phân tích, nặng cho câu tra cứu thường.
- [How Good are LLM-based Rerankers?](https://arxiv.org/html/2508.16757v1) (8/2025): so 22 cách xếp hạng lại; reranker nhỏ như MonoT5-3B gần bằng GPT-4, và điểm giảm 5–15% với câu hỏi mới chưa gặp. Liên quan: vừa, để chọn reranker hợp chi phí.

### Viết lại câu hỏi, tìm nhiều bước và tìm theo vòng

- [Inference Scaling for Long-Context RAG (DRAG, IterDRAG)](https://www.iclr.cc/virtual/2025/oral/31886) (Google, ICLR 2025, Oral): tăng tính toán lúc trả lời bằng cách đưa thêm tài liệu và tách câu hỏi thành nhiều bước; hơn RAG thường tới 58,9%. Liên quan: vừa đến cao.
- [CoRAG](https://arxiv.org/abs/2501.14342) (Microsoft, NeurIPS 2025): dạy model tự viết lại câu hỏi theo từng bước tìm. Hơn 10 điểm EM trên hỏi đáp nhiều bước. Chưa thấy mã. Liên quan: vừa.
- [Search-o1](https://aclanthology.org/2025.emnlp-main.276/) (EMNLP 2025): model suy luận tự gọi tìm kiếm khi chưa chắc, kèm bước rút gọn tài liệu trước khi đưa vào chuỗi suy luận. Có [mã](https://github.com/RUC-NLPIR/Search-o1). Liên quan: vừa, dùng được với bất kỳ model suy luận nào.
- [ThinkQE](https://preview.aclanthology.org/new-sigs/2025.findings-emnlp.965/) (EMNLP 2025 Findings) và [PAR2-RAG](https://aclanthology.org/2026.acl-industry.118/) (ACL 2026 Industry): mở rộng câu hỏi hoặc lập kế hoạch trước khi tìm, không cần huấn luyện. PAR2-RAG báo hơn IRCoT tới 23,5% độ chính xác. Liên quan: vừa.

### Rút gọn ngữ cảnh

- [Provence](https://arxiv.org/html/2501.16214v1) (Naver, ICLR 2025) và [XProvence](https://arxiv.org/abs/2601.18886) (1/2026): reranker kiêm bộ cắt câu thừa, bỏ 50–80% ngữ cảnh, sinh câu trả lời nhanh hơn 1,2–2 lần. XProvence dựa trên BGE-M3, đa ngôn ngữ. Liên quan: cao.
- [PISCO](https://aclanthology.org/2025.findings-acl.800) (ACL 2025 Findings), [REFRAG](https://arxiv.org/abs/2509.01092) (Meta), [CLaRa](https://arxiv.org/abs/2511.18659) (Apple): nén tài liệu thành vector, cần sửa hoặc huấn luyện lại model sinh. REFRAG báo thời gian ra token đầu nhanh 30,85 lần. Liên quan: thấp với dự án ở giai đoạn đầu.
- Cảnh báo: [Compression Is Not Evaluation-Neutral](https://arxiv.org/pdf/2606.21807) (6/2026) thấy 35,7% câu đúng trên bằng chứng gốc thành sai sau khi nén. Mọi bộ nén phải thử lại trên dữ liệu của mình.

### GraphRAG thế hệ mới

Xu hướng 2026: đồ thị dựng bằng nhận diện thực thể, không gọi LLM, chạy rẻ mà ngang hoặc hơn HippoRAG 2. Mức lợi chỉ khoảng 1–7 điểm và chủ yếu trên bộ hỏi đáp nhiều bước dựa trên Wikipedia.

- [LinearRAG](https://arxiv.org/html/2510.10114v1) (ICLR 2026): đồ thị thực thể, câu và đoạn, dựng bằng spaCy. 2Wiki 63,7 so với HippoRAG 2 55,0; lập chỉ mục 250 giây so với 1.147 giây. [Mã nguồn](https://github.com/DEEP-PolyU/LinearRAG). Liên quan: cao nếu cần đồ thị; với tiếng Việt cần model nhận diện thực thể tiếng Việt.
- [HippoRAG 2](https://proceedings.mlr.press/v267/gutierrez25a.html) (ICML 2025): vẫn là mốc so sánh. Trong [GraphRAG-Bench](https://arxiv.org/html/2506.05690v3) (ICLR 2026) nó là phương pháp đồ thị tốt nhất: 53,4 so với 42,9 của RAG có reranker ở câu hỏi suy luận phức tạp, nhưng ngang RAG ở câu hỏi dữ kiện đơn giản. Microsoft GraphRAG tốn khoảng 331 nghìn token mỗi câu hỏi trong cùng benchmark.
- [EHRAG](https://arxiv.org/html/2604.17458), [FlowRAG](https://arxiv.org/html/2606.17856), [HELP](https://arxiv.org/pdf/2602.20926), [Quest-GNN](https://arxiv.org/html/2510.11541v2) (SIGIR 2026): các biến thể 2026, mỗi bài hơn LinearRAG hoặc HippoRAG 2 vài điểm; HELP nhanh hơn 16–29 lần. Phần lớn chưa qua phản biện. Liên quan: vừa.

### Đọc tài liệu dài bằng agent và bộ nhớ

Đây là hướng mạnh nhất của 2026 cho từng tài liệu dài: agent tự tìm, mở và đọc từng phần thay vì chia đoạn sẵn.

- [SCOUT](https://arxiv.org/html/2605.04496v1) (ICML 2026 theo đầu bài báo): agent dùng ba công cụ Grep, Scan, Read trên văn bản gốc, không chia đoạn, không chỉ mục, ghi lại từng dữ kiện kèm vị trí. Với Claude Sonnet 4.5: LooGLE-v2 78,7% so với 68,5% khi nạp cả tài liệu vào Gemini 3 Pro; ít token hơn tới 8 lần. Huấn luyện thêm giúp Qwen2.5-72B từ 28,3 lên 55,4. Liên quan: cao.
- [DocDancer](https://arxiv.org/html/2601.05163v1) (1/2026): agent hỏi đáp PDF đa phương thức với công cụ Search và Read. Qwen3-30B-A3B sau tinh chỉnh đạt MMLongBench-Doc 54,4 và DocBench 81,2. Liên quan: cao.
- [Recursive Language Models](https://arxiv.org/abs/2512.24601) (NeurIPS 2026): model coi đầu vào dài như một môi trường và tự gọi lại chính nó trên từng phần. Với GPT-5, trung vị hơn cách tóm tắt dồn ngữ cảnh 26%. [Mã nguồn](https://github.com/alexzhang13/rlm). Liên quan: cao cho kho rất lớn.
- [MemAgent](https://iclr.cc/virtual/2026/oral/10007826) (ICLR 2026, Oral): đọc từng khúc với bộ nhớ ghi đè được, huấn luyện ở 8 nghìn token mà chạy được tới 3,5 triệu token, mất dưới 10%. Liên quan: cao nếu muốn dùng model nhỏ tự chạy.
- [SPD-RAG](https://arxiv.org/html/2603.08329) (3/2026): mỗi tài liệu một agent con. Trên Loong đạt 58,1 so với 33,0 của RAG thường, vẫn thua nạp cả tài liệu (68,0) nhưng chỉ tốn 38% chi phí. Liên quan: vừa, cho việc so nhiều hợp đồng.
- [LaRA](https://proceedings.mlr.press/v267/li25dv.html) (ICML 2025): 2.326 bài thử, 11 model, kết luận không có bên thắng tuyệt đối giữa RAG và ngữ cảnh dài. Có [mã](https://github.com/Alibaba-NLP/LaRA). Liên quan: cao, như bộ khung đánh giá.
- Về PageIndex: một bài 4/2026 ([Adaptive Query Routing](https://arxiv.org/html/2604.14222v1)) đo cách đọc theo cây mục lục được 0,938 so với 0,821 của RAG vector trên 50 câu FinanceBench, đo bằng điểm chấm liên tục của GPT-4o-mini chứ không phải độ chính xác; bài này không thử tái lập con số 98,7% của PageIndex, và cách đọc theo cây đạt điểm cao nhất trong bài [sửa sau audit]. Mẫu quá nhỏ nên chỉ là bằng chứng yếu.

### Tự kiểm, tự sửa và trích dẫn

- [Sufficient Context](https://proceedings.iclr.cc/paper_files/paper/2025/hash/33dffa2e3d2ab74a783d1a8c292f66d9-Abstract-Conference.html) (Google, ICLR 2025): model mạnh thường trả lời sai thay vì từ chối khi ngữ cảnh thiếu; thêm bước kiểm “ngữ cảnh đã đủ chưa” tăng tỉ lệ đúng trong số câu đã trả lời 2–10%. Liên quan: cao.
- [Trust-Align](https://arxiv.org/html/2409.11242v4) (ICLR 2025, Oral): thước đo Trust-Score cho việc từ chối đúng, trả lời đúng và trích dẫn đúng, kèm 19 nghìn mẫu DPO. LLaMA-3-8B hơn phương pháp trước 12,6 điểm trên ASQA. [Mã nguồn](https://github.com/declare-lab/trust-align). Liên quan: cao.
- [CTRL-RAG](https://arxiv.org/html/2603.04406v1) (3/2026): thưởng cho model khi câu trả lời phụ thuộc thật vào tài liệu. Độ trung thành với ngữ cảnh 89,4 so với 84,7. Mã “sắp có”. Liên quan: vừa đến cao.
- [DeepRAG](https://iclr.cc/virtual/2026/poster/10009155) (ICLR 2026): ở mỗi câu hỏi con, model tự quyết có cần tìm hay không; báo tăng 25,41% độ chính xác tương đối. Liên quan: vừa.
- Kiểm chứng độc lập: [Adaptive Retrieval Without Self-Knowledge?](https://aclanthology.org/2025.acl-long.319/) (ACL 2025) so 35 cách và thấy ước lượng độ không chắc chắn đơn giản ngang các hệ phức tạp ở câu hỏi một bước, với ít lần gọi model hơn nhiều. Hệ phức tạp chỉ thắng ở câu hỏi nhiều bước.

### Agent tìm kiếm huấn luyện bằng RL

Nhóm này mạnh trên benchmark tìm web, nhưng ít áp dụng thẳng cho tài liệu nội bộ và có vấn đề rò rỉ đáp án.

- [s3](https://aclanthology.org/2025.emnlp-main.1095) (EMNLP 2025): chỉ huấn luyện bộ tìm, giữ nguyên model trả lời; 2,4 nghìn mẫu thắng các bản dùng nhiều hơn 70 lần trên 6 bộ hỏi đáp chung và 5 bộ y khoa. Liên quan: cao nếu muốn tự huấn luyện.
- [Tongyi DeepResearch](https://arxiv.org/html/2510.24701v2) (Alibaba, 10/2025): agent MoE 30B mở trọng số. BrowseComp 43,4; GAIA 70,9; FRAMES 90,6. Liên quan: vừa.
- [ASearcher](https://arxiv.org/html/2508.07976v3) (NeurIPS 2025 workshop) và [SMTL](https://arxiv.org/html/2602.22675) (2/2026): RL bất đồng bộ cho hơn 40 lượt tìm; SMTL đạt BrowseComp 48,6 với ít hơn 70,7% số bước. Liên quan: vừa.
- [How to Train Your Deep Research Agent?](https://arxiv.org/html/2602.19526v1) (2026): thí nghiệm có kiểm soát trên Search-R1, thấy GRPO kém ổn định nhất, REINFORCE tốt nhất. Hữu ích như công thức huấn luyện.
- Cảnh báo: [Search-Time Data Contamination](https://arxiv.org/html/2508.13180v1) (Scale AI) và [một nghiên cứu 6/2026](https://arxiv.org/pdf/2606.05241) thấy agent tìm được đáp án đã bị đăng lên mạng; điểm bị thổi lên tới khoảng 4%. Nhiều chênh lệch 1–2 điểm EM được báo trên bộ chỉ 125 câu.

### Benchmark và đánh giá

- [ViDoRe V3](https://arxiv.org/html/2601.08620v2) (ACL 2026): 26 nghìn trang doanh nghiệp, 3.099 câu hỏi có người kiểm, 6 ngôn ngữ châu Âu. Khả năng chỉ đúng vùng trên trang của máy còn rất yếu: F1 khoảng 0,09 so với 0,60 giữa người với người.
- [UniDoc-Bench](https://arxiv.org/html/2510.03663) (Salesforce, 1/2026): khoảng 70 nghìn trang PDF ở 8 lĩnh vực. Ghép chữ và ảnh đạt 0,654, chỉ chữ 0,619, chỉ ảnh khoảng 0,53.
- [MMLongBench-Doc](https://llm-stats.com/benchmarks/mmlongbench-doc): điểm cao nhất hiện khoảng 62,8 (Nemotron 3.5 Super VL), đều tự công bố. Các agent RAG với model 7B chỉ đạt 28–41, tức model lớn đọc thẳng vẫn hơn RAG dùng model nhỏ.
- [BRIGHT](https://arxiv.org/pdf/2508.07995): bộ tìm kiếm cần suy luận; DIVER đạt nDCG@10 46,8.
- [FinRAGBench-V](https://arxiv.org/abs/2505.17471v2): RAG trên báo cáo tài chính có trích dẫn bằng hình, hơn 110 nghìn trang Trung và Anh.

### Tài liệu tiếng Việt

- [VN-MTEB](https://aclanthology.org/2026.findings-eacl.86) (EACL 2026 Findings): 41 bộ dữ liệu tiếng Việt cho embedding, dịch từ MTEB rồi lọc bằng LLM. Dùng để chọn embedding, nhưng nhớ là dữ liệu dịch, không phải văn bản gốc tiếng Việt.
- [Vietnamese\_Embedding](https://huggingface.co/AITeamVN/Vietnamese_Embedding) (AITeamVN, 2025): bge-m3 tinh chỉnh trên khoảng 300 nghìn bộ ba tiếng Việt, Apache-2.0. Zalo Legal 2021: Acc@1 0,727 so với 0,568 của bge-m3. Chỉ có trên trang model, không có bài báo.
- [DRiLL ở VLSP 2025](https://preview.aclanthology.org/anlp-naacl/2025.vlsp-1.20.pdf) (FPT.AI): BM25 + bge-m3 lấy 100 kết quả, rồi bge-reranker-v2-m3 có ngưỡng điểm, rồi tinh chỉnh reranker trên mẫu khó. Gắn tiêu đề các cấp vào từng điều luật giúp nhiều. F2 0,706 so với 0,498 của mốc so sánh.
- [VLQA](https://arxiv.org/html/2507.19995v1) (7/2025) và [VLegal-Bench](https://arxiv.org/pdf/2512.14554v3) (12/2025): bộ hỏi đáp và suy luận luật tiếng Việt, có phần phát hiện điều khoản hợp đồng không công bằng (tốt nhất 73,5%). Dữ liệu chưa công bố rõ.
- [ViInfographicVQA](https://arxiv.org/html/2512.12424v1) (12/2025): 6.747 infographic tiếng Việt, 20.409 câu hỏi; tốt nhất ANLS 71,02 với một ảnh, 55,47 với nhiều ảnh. Có mã và dữ liệu.

## Nên thử gì trước

Thứ tự dưới đây đi từ việc rẻ, chắc chắn có lợi đến việc tốn công hơn. Mỗi bước chỉ làm tiếp khi bộ đánh giá ở bước 1 cho thấy còn yếu ở đúng chỗ đó.

1. **Bộ đánh giá riêng trước tiên:** 100 đến 200 câu hỏi thật trên tài liệu tiếng Việt của bạn, chia theo loại (tra cứu một chi tiết, nhiều bước, tổng hợp, bảng và biểu đồ, câu hỏi không có đáp án). Lý do: chưa benchmark công khai nào có PDF tiếng Việt, và nhiều con số trên đây chưa được kiểm chứng. Có thể mượn cách chia của LaRA và ViDoRe V3.
2. **Phân tích PDF:** chạy thử PaddleOCR-VL-1.8 và MinerU2.5-Pro trên 20 đến 30 trang mẫu tiếng Việt, gồm cả bản scan và bảng. Chọn bên nào giữ đúng dấu tiếng Việt và cấu trúc bảng.
3. **Tìm lai và xếp hạng lại:** BM25 + embedding (thử Vietnamese\_Embedding, bge-m3, Qwen3-Embedding) lấy khoảng 100 đoạn, rồi reranker (bge-reranker-v2-m3 hoặc Qwen3-Reranker). Gắn tiêu đề mục và tên tài liệu vào từng đoạn như DRiLL. Đây là bước có lợi lớn nhất đã được đo: khoảng +13 điểm nDCG@10 trong ViDoRe V3.
4. **Biết từ chối và trích dẫn:** thêm bước kiểm “ngữ cảnh đã đủ chưa” theo Sufficient Context, bắt trích dẫn trang hoặc câu như LongCite, đo bằng Trust-Score. Việc này chỉ cần viết prompt và một bước kiểm, chưa cần huấn luyện.
5. **Agent đọc tài liệu dài:** cho LLM mạnh dùng các công cụ tìm theo từ khóa, mở mục lục và đọc trang theo kiểu SCOUT hoặc DocDancer, dùng cho câu hỏi tổng hợp và nhiều bước. So với bước 3 trên cùng bộ câu hỏi.
6. **Ảnh trang cho tài liệu nhiều hình:** chỉ thêm ColEmbed V2 hoặc ColQwen khi bộ đánh giá cho thấy câu hỏi về biểu đồ còn sai nhiều. Ghép cả chữ và ảnh vào ngữ cảnh, như UniDoc-Bench gợi ý.
7. **Để sau:** Provence/XProvence khi chi phí token thành vấn đề; LinearRAG khi câu hỏi xuyên nhiều tài liệu còn yếu; s3 hoặc RL khi đã có dữ liệu và muốn tự chạy model nhỏ.

## Độ tin cậy của các con số

Hầu hết kết quả trong tài liệu là do nhóm tác giả tự công bố, trên benchmark tiếng Anh hoặc tiếng Trung. Những chỗ đã có kiểm chứng độc lập:

- **Kiểm chứng ủng hộ:** ViDoRe V3, UniDoc-Bench và LIMIT cùng ủng hộ thiết kế lai chữ + ảnh, giữ BM25 và có bước xếp hạng lại. GraphRAG-Bench xác nhận đồ thị chỉ có lợi ở câu hỏi nhiều bước. Bản tái lập ReasonEmbed cho kết quả khớp. ReasonRank tái lập được 38,0, khớp 38,03 ở bảng chính của bài (40,6 chỉ ở cấu hình đặc biệt) [sửa sau audit].
- **Kiểm chứng cho kết quả thấp hơn:** Con số 98,7% của PageIndex chưa có ai tái lập [sửa sau audit]. Agent tìm kiếm RL bị thổi điểm do rò rỉ đáp án. Nén ngữ cảnh làm đổi kết quả đánh giá.
- **Chưa kiểm được:** nơi đăng của một số bài (MoLoRAG, FinRAGBench-V, EHRAG, FlowRAG; SCOUT ghi ICML 2026 theo đầu bài báo), giấy phép của Nemotron ColEmbed V2 và MinerU, mức hỗ trợ tiếng Việt của Qwen3 và XProvence. Riêng bảng xếp hạng MMLongBench-Doc là số tự công bố của các hãng.

Các trang nguồn được dẫn link ngay tại tên từng bài ở trên. Số liệu đối chiếu đến ngày 20/12/2026; trang arXiv và kho mã có thể đã cập nhật sau ngày này.
