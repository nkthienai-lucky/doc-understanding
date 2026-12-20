# Audit toàn bộ tài liệu — `2026-12-20`

- **Phạm vi:** mọi file ở commit `1783622` (README, STATUS, LESSONS, CONVENTIONS, AGENTS, docs/01–03, ADR-001..004, research R01–R03, CI, verify.sh, PR template)
- **Cách làm:** bốn subagent chạy song song, độc lập, mỗi subagent nhận file chứ không nhận kết luận của nhau: (1) kiểm nguồn từng con số với nguồn gốc, (2) kiểm nhất quán và chỗ thiếu giữa các file, (3) red-team thiết kế CPU dưới 1 giây (có chạy thí nghiệm nhỏ), (4) tìm ý tưởng phá cách có trần cao hơn. Báo cáo gốc: [01-facts](./2026-12-20/01-facts.md) · [02-consistency](./2026-12-20/02-consistency.md) · [03-redteam](./2026-12-20/03-redteam.md) · [04-ideas](./2026-12-20/04-ideas.md)
- **Kết quả sửa:** nhánh `docs/audit-2026-12-20`, một PR vào `main`

---

## 1. Tóm tắt

Hình dạng thiết kế đúng (trả lời hai nhịp, việc nặng làm lúc nạp, luật đơn giản trước bộ định tuyến, tìm kiếm tại chỗ), nhưng **các con số lạc quan cùng một chiều**, và có **hai lỗi đúng/sai kiêm bảo mật**: lọc quyền đặt sau top-k, và bộ đệm câu trả lời không theo quyền hay phiên bản kho. Ngoài ra có 6 con số sai so với nguồn, 4 con số gán sai nguồn, 4 lỗi số học, và giao thức đánh giá tự mâu thuẫn về số lần chạy `held-out`.

| Hướng audit | Kết quả |
|---|---|
| Kiểm nguồn | 94 dòng (hơn 120 con số): 67 đúng, 14 đúng nhưng thiếu ngữ cảnh quan trọng, 6 sai, 4 sai nguồn, 2 không kiểm được, 1 tự công bố mà ghi là độc lập; 18 phép tính, 4 sai |
| Nhất quán | 54 vấn đề: 2 Critical, 23 Major, 29 Minor |
| Red-team | 4 Critical, 13 Major; 9 con số thiết kế được ước lại |
| Ý tưởng | 30 ý, xếp hạng, 5 ADR đề xuất |

## 2. Lỗi quan trọng nhất (đã sửa trong PR)

| # | Lỗi | Nguồn audit | Sửa ở đâu |
|---|---|---|---|
| 1 | **Lọc quyền sau top-k**: người chỉ đọc được phần nhỏ kho nhận kết quả rỗng hoặc sai | Red-team C1, nhất quán Critical #2 | ADR-005, docs/02 §4, PRD Goal 4, Q8 |
| 2 | **Bộ đệm và cặp hỏi đáp không theo quyền và phiên bản kho**: câu trả lời của người A có thể trả cho người B, trích tài liệu B không được đọc; embedding coi "2023" và "2024" gần như giống nhau | Red-team C2 | ADR-005 |
| 3 | **`held-out` tự mâu thuẫn**: chỗ ghi "một lần mỗi milestone" (tới 5 lần), chỗ ghi "một lần ở cuối" | Nhất quán Critical #1 | docs/03 §4, AGENTS, PR template, STATUS, PRD |
| 4 | **BM25 âm tiết tăng chi phí theo cỡ kho**: đo 36,4 ms p50 mỗi 1 triệu đoạn, một luồng (kho giả lập); ở mức lớn cần hàng nghìn nhân chỉ cho BM25 | Red-team C3 | docs/02 §4, §6; ADR-007 |
| 5 | **Chi phí nạp tài liệu chưa được tính**: VLM parser cho ~300 triệu trang khoảng 39 nghìn giờ A100 | Red-team C4 | docs/02 §3 (định tuyến theo loại trang) |
| 6 | **Mốc B dưới 1 giây không đạt như thiết kế**: mốc A + bước kiểm "đủ ngữ cảnh" 0,5–2 s + đọc prompt; prompt 3–5 đoạn ước 1,1–2,4 nghìn token chứ không phải 600–800 | Nhất quán, red-team M7 | docs/02 §1, §4; ADR-002; ADR-008 |
| 7 | **Xếp hạng lại đắt hơn ước tính**: bản int8 đã tối ưu đo 904 ms cho 20 × 256 token trên 4 vCPU, nên số 650 ms "mức bi quan" là sai; cắt 192 token làm mất 30–45% đoạn | Red-team M1, M2 | docs/02 §3, §4; ADR-008; R03 |

## 3. Con số sai đã sửa trong research notes và tài liệu thiết kế

Các chỗ sửa trong R02/R03 có đánh dấu `[sửa sau audit]` ngay tại dòng.

| Chỗ | Bản cũ | Đã sửa thành |
|---|---|---|
| R02, LESSONS: PaddleOCR-VL-1.8 | "Tiếng Việt chưa có trong danh sách" | Có tiếng Việt trong MDPBench, 88,15 (tốt nhất 91,15); phần VLM cần GPU |
| R02, LESSONS: PageIndex | "Không tái lập được 98,7%" | Bài được dẫn dùng điểm chấm liên tục, không thử tái lập; cách đọc theo cây đạt cao nhất trong bài; 98,7% chưa ai tái lập |
| R02, LESSONS: ReasonRank | "Đo lại thấp hơn 2,6–10,3 điểm" | 40,6 chỉ ở cấu hình đặc biệt; bảng chính 38,03; tái lập 38,0 (30,3 khi bộ tìm vòng đầu yếu) |
| R02: ReasonEmbed | 36,9 so với 38,1 | 36,9 so với 37,1 (bản 4B) |
| R02: Nemotron ColEmbed V2 | "Trên nền Qwen3-VL" | Bản 3B trên Eagle 2 / Llama-3.2-3B |
| R02: Qwen3 reranker 72,94 | Không ghi cỡ | Ghi rõ bản 8B |
| R03: ScyllaDB | p99 6–18 ms | p99 5,5–14,6 ms (k=10), 7,8–15,2 ms (k=100), 768 chiều, Graviton |
| R03, LESSONS: bộ đệm AWS | "0,11 s thay vì 6,5 s" | Đó là một câu ví dụ; trung bình 1,84 s so với 4,35 s; khoảng 7% câu trúng bị trả sai |
| R03: vLLM Semantic Router | Xếp vào "decision model một lượt" | Là hệ định tuyến dựng từ heuristic và bộ phân loại encoder |
| R03: Intel 2,8× / 7,9× | "AMX nhanh hơn", nguồn blog HF 3/2024 | IPEX + BF16 + AMX thế hệ 4 so với Xeon thế hệ 2, bài watsonx 9/2024 |
| R03: "~16 luồng" trên EPYC | "Đo độc lập" | Tác giả llm.asm tự công bố |
| R03: Qdrant reranker 131–191 ms | "Trên 14 nhân" | p50 trên MacBook M4 Max, không phải p95 máy chủ x86 |
| R03, ADR-004: Flash-Lite 4,47 s | Đầu vào cho lập luận "API chậm vài giây" | Có tính thời gian suy luận; Vercel đo p50 khoảng 0,5 s |
| R03: Margin-Gated 4,5–5× | Như số đo | Độ trễ mô phỏng |
| R03: Lucene 10.3, LIRK-Bench | 4/2025; 10/2026 | Phần Lucene 10.3 bổ sung 11/2025; LIRK-Bench 12/2026, 0,4% chỉ là phần MaxSim trong một lần gọi |
| R03, docs/02, ADR-002, LESSONS: tổng mốc A | 300–350 ms (R03 có chỗ ghi 300–400) | Các dòng cộng lại 252–352 ms, chưa gồm fan-out, hàng đợi, đọc nội dung đoạn |
| R03, docs/02, ADR-003: giây-nhân LLM 1,7B | 10–25 | (800/256 + 100/28,1) × 4 ≈ 27 theo chính số tự đo; red-team ước 20–40 |
| R03, ADR-003: LLM so với tìm kiếm | 5–10 lần | 3–7 lần theo chính bảng (70–175 so với 24) |
| R03, ADR-003: chấm 4.000 token bằng LLM | "Vài giây" | Khoảng 9 giây (0,6B) đến 17 giây (1,7B) |
| docs/02: LambdaMART | Bớt ~60% xếp hạng lại | 0–33% so với ngân sách 20–30 đoạn (60% là so với 50 đoạn) |

## 4. Thay đổi về nhất quán và chỗ thiếu (đã sửa)

- **Giao thức đánh giá** (docs/03 viết lại): tập `train` riêng cho bộ định tuyến, LambdaMART và ngưỡng bộ đệm; quy trình tạo câu hỏi (người viết, hướng dẫn, gắn nhãn hai lần với Cohen's κ, tối thiểu mỗi loại câu, tối thiểu 15% câu không có đáp án); bằng chứng vàng tính theo span chứa đáp án; phiên bản giao thức và hash SHA-256; tối đa ba vòng tinh chỉnh mỗi phiên bản; `held-out` một lần duy nhất ở cuối `M5` với cấu hình đăng ký trước; model chấm chạy tại chỗ; chỉ số mốc A (Hit@1, "không tìm thấy" đúng), tỉ lệ dừng sai của bộ định tuyến, tỉ lệ trả sai của bộ đệm; kiểm thử tải vòng mở; bảng ngưỡng chấp nhận §7.
- **Kiến trúc** (docs/02 viết lại): cột nguồn bằng chứng cho mọi dòng ngân sách; khâu fan-out/hàng đợi; bộ đệm gần nghĩa đặt sau khi mã hóa câu hỏi; định tuyến loại trang lúc nạp; chia đoạn ≤ 180 token; gộp đoạn trùng; nhị phân sau khi trừ trung bình (red-team: recall@10 0,857 → 0,996 trên vector giả lập); int8 trong RAM hoặc NVMe gắn máy; ước lượng số nhân sửa lại; mục bảo mật (prompt injection qua PDF, sandbox parser, xóa lan tới bộ đệm).
- **STATUS:** thêm Q8 (quyền, tenant), Q9 (máy mục tiêu, ngân sách), Q10 (dùng thương mại, giấy phép model), Q11 (dữ liệu cá nhân, giao diện), Q12 (đợt dùng thử, nhật ký câu hỏi); cổng M1–M5 tham chiếu docs/03 §7; "chữ" đổi thành "token".
- **PRD:** Goal 4 về quyền truy cập; mốc A mục tiêu theo mức đã chốt thay vì "mọi mức"; non-goal fine-tune làm rõ là "nạp kiến thức".
- **ADR-001..004:** bỏ đường "nạp thẳng cả kho vào ngữ cảnh" khỏi đường hỏi; số liệu sửa; ADR-004 so giá CPU/GPU trước `M1`.

## 5. Chưa sửa, cần chủ repo hoặc để milestone sau

| Việc | Vì sao chưa làm |
|---|---|
| Trả lời Q1–Q12 | Chỉ chủ repo biết |
| Hợp đồng API hai nhịp, định dạng trích dẫn (trang vật lý hay số trang in), câu từ chối cố định (đề xuất `docs/04`) | Phụ thuộc giao diện (Q11) |
| `eval/GUIDELINE.md`, `registered-configs.json` | Thuộc `M1` |
| Đặc tả quan sát hệ thống, che dữ liệu cá nhân tiếng Việt trong log | Phụ thuộc Q11 |
| Ngân sách "tài liệu mới tìm thấy sau bao lâu" | Chờ chủ repo |
| Phần lớn 29 vấn đề Minor (văn nói "mình/bạn" trong research notes, mẫu `.gitignore` chưa neo…); một số đã sửa kèm (ví dụ #53, "chữ" → "token") | Xem [02-consistency](./2026-12-20/02-consistency.md); #47 (giá trị `PRIVACY_MODE` chưa định nghĩa) đã đóng `2026-12-20` ở [ADR-004](../adr/ADR-004-local-retrieval-optional-api-llm.md): `gateway` hoặc `strict` |
| Các dòng UNVERIFIABLE (ReasonRank ở ACL 2026, "~6 điểm" RAG so GraphRAG, 331 nghìn token mỗi câu của GraphRAG, ngày UniDoc-Bench, độ trễ YDF) | Không tìm được nguồn gốc; giữ nguyên, coi là chưa kiểm |
| Giấy phép model ứng viên (jina-reranker-v2, Vi-Qwen2-RAG, ViRanker, jina-colbert-v2, MinerU, ColEmbed) | Cần đọc model card và chờ Q10 |

## 6. Ý tưởng mới: ba ý đáng làm trước

Bảng đầy đủ 30 ý: [R04](../research/04-IMPROVEMENT-IDEAS-RANKED.md).

1. **Sinh câu hỏi lúc nạp, dùng cho năm việc** (ADR-006): mở rộng BM25, ngân hàng câu hỏi, tinh chỉnh embedder/reranker, chưng cất reranker nhỏ, nhãn cho bộ định tuyến. Lợi lớn nhất về trần chất lượng (bằng chứng A bằng tiếng Anh, GPL tới +9,3 nDCG@10).
2. **Reranker kiêm bộ đọc** (ADR-008): mốc A trả đoạn trả lời và biết nói "không tìm thấy"; đầu "có đáp án" thay bước kiểm 0,5–2 s; prompt LLM chỉ còn câu bằng chứng. Có thể là cách bớt gọi LLM nhiều nhất (bằng chứng B cho từng phần, D khi gộp).
3. **Tìm kiếm không phân biệt dấu + cắt âm tiết phổ biến** (ADR-007): rẻ nhất, làm được ngay ở `M1`, vừa sửa recall với câu gõ không dấu vừa giảm chi phí BM25 khoảng 3 lần (đo trên kho giả lập).

Thêm hai ADR: **ADR-005** (quyền và độ đúng bộ đệm) và **ADR-009** (giải mã suy đoán chép từ ngữ cảnh + trích dẫn ép bằng grammar). Cả năm ADR mới đều **Proposed**, mỗi cái có cổng thử trên `dev`.

## 7. Giới hạn của audit

- Thí nghiệm red-team chạy trên máy ảo 4 vCPU (Xeon có AVX-512 VNNI và AMX), model **trọng số ngẫu nhiên** vì không tải được model thật, kho văn bản giả lập: chỉ cho số về tốc độ, không cho số về chất lượng. Tỉ lệ token/âm tiết tiếng Việt là ước lượng.
- Phần lớn bằng chứng của các ý tưởng là tiếng Anh hoặc MS MARCO; với tiếng Việt cần đo lại trên `dev`.
- Số dòng `file:line` trong các báo cáo gốc trỏ vào commit `1783622`, trước khi sửa.
- PR sửa lỗi đã qua một lượt review đối kháng độc lập: 0 lỗi chặn, 15 nên sửa, 4 tùy chọn; tất cả đã được xử lý trước khi merge.
- Không số nào trong audit được ghi vào Benchmark Ledger.
