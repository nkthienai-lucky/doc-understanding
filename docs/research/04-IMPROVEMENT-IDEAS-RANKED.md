# R04 — Ý tưởng cải tiến mạnh hơn, xếp hạng theo bằng chứng

- **Ngày:** `2026-12-20`
- **Loại tài liệu:** Pre-Code Research, tóm tắt tiếng Việt của báo cáo "ý tưởng phá cách" trong [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md). Bản đầy đủ (tiếng Anh, có cơ chế, rủi ro, nguồn từng ý): [docs/audits/2026-12-20/04-ideas.md](../audits/2026-12-20/04-ideas.md)
- **Liên quan:** [ADR-005..009](../adr/)

---

## Điều quan trọng nhất

Theo chính số của R03, một câu trả lời LLM tốn khoảng 10–27 giây-nhân, xếp hạng lại khoảng 2–7, mã hóa câu hỏi khoảng 0,1. Vì vậy làm mã hóa câu hỏi nhanh hơn gần như không tiết kiệm gì. Các ý đáng làm là những ý **tránh, rút ngắn hoặc tăng tốc LLM**, hoặc **thu nhỏ reranker**. Đòn bẩy chất lượng lớn nhất là **huấn luyện bộ tìm và reranker trên câu hỏi sinh từ chính kho tài liệu**; bản M0 có sinh cặp hỏi đáp nhưng chỉ dùng làm bộ đệm.

## Mức bằng chứng

**A:** có tái lập độc lập hoặc nhiều kết quả qua phản biện · **B:** một kết quả qua phản biện hoặc benchmark nhà làm có uy tín · **C:** preprint/blog tự công bố · **D:** suy luận, chưa có số đo. Hầu hết bằng chứng là tiếng Anh; với tiếng Việt thường hạ một mức.

## Xếp hạng (giá trị kỳ vọng ÷ chi phí; G = lợi 1–5, P = xác suất có lợi, C = chi phí 1–5)

| # | Ý tưởng | G | P | C | Bằng chứng | Nhắm vào | ADR |
|---|---|---|---|---|---|---|---|
| 1 | Tìm kiếm không phân biệt dấu, chịu gõ sai (hai trường BM25 có dấu / bỏ dấu, sửa lỗi Telex/VNI) | 3 | 0,8 | 1 | C (độ lớn chưa biết) | Recall với câu gõ không dấu | ADR-007 |
| 2 | Giải mã suy đoán chép từ ngữ cảnh (n-gram / prompt lookup) | 3 | 0,6 | 1 | B/C trên GPU, D trên CPU | Thời gian viết, giây-nhân LLM | ADR-009 |
| 3 | Vector nhị phân + Matryoshka, có cổng recall cho từng model (đã có trong thiết kế) | 2 | 0,8 | 1 | B/C | RAM ở mức lớn | docs/02 §6 |
| 4 | Trích dẫn ép bằng grammar | 2 | 0,7 | 1 | C/D | Trích dẫn hợp lệ | ADR-009 |
| 5 | Kết hợp tuyến tính có trọng số thay RRF (chỉnh trên `dev`) | 2 | 0,6 | 1 | B (tiếng Việt) | Chất lượng | ADR-007 |
| 6 | Gộp đoạn trùng gần nhau lúc nạp | 2 | 0,6 | 1 | C/D | Cỡ chỉ mục, chỗ trong top-k | docs/02 §3 |
| 7 | Sinh câu hỏi lúc nạp, dùng cho năm việc | 5 | 0,7 | 3 | A (tiếng Anh) | Trần chất lượng, nhãn cho bộ định tuyến | ADR-006 |
| 8 | Bộ đệm kết quả tìm kiếm + bộ đệm câu trả lời có ngưỡng riêng từng mục | 3 | 0,7 | 2 | B | CPU, độ đúng bộ đệm | ADR-005 |
| 9 | Prompt chỉ gồm câu bằng chứng | 4 | 0,5 | 2 | B (cẩn thận) | Thời gian đọc prompt | ADR-008 |
| 10 | doc2query-- (câu hỏi sinh đã lọc thêm vào BM25) | 3 | 0,6 | 2 | A (tiếng Anh) | Chất lượng, không tốn lúc hỏi | ADR-006 |
| 11 | Reranker nhỏ chưng cất cho tiếng Việt | 4 | 0,6 | 3 | A (tiếng Anh) / D (tiếng Việt) | Mốc A, giây-nhân xếp hạng lại | ADR-008 |
| 12 | Tìm trong lúc người dùng gõ, gợi ý câu hỏi từ ngân hàng | 3 | 0,5 | 2 | D | Độ trễ cảm nhận | — |
| 13 | Reranker kiêm bộ đọc (đoạn trả lời + câu bằng chứng + "có đáp án") | 4 | 0,55 | 3 | B / D khi gộp | Mốc A thành câu trả lời; bỏ bước kiểm 0,5–2 s | ADR-008 |
| 14 | Ngân hàng câu hỏi như một kênh tìm riêng (PAQ/RePAQ) | 4 | 0,5 | 3 | B | Tránh gọi LLM | ADR-006 |
| 15 | So sánh tách từ với âm tiết | 1,5 | 0,4 | 1 | C/D | Chất lượng (nhỏ) | ADR-007 |
| 16 | Tinh chỉnh model sinh 0,6–1,7B kiểu RAFT (bám nguồn, trích dẫn, từ chối) | 4 | 0,5 | 4 | B / D | Giây-nhân LLM, từ chối đúng | ADR-009 |
| 17 | Gom cụm nhật ký câu hỏi, làm ấm bộ đệm giờ thấp điểm | 2 | 0,5 | 2 | D | Tỉ lệ trúng | — |
| 18 | Bảng → SQL, "thẻ trả lời" cho thực thể/điều khoản | 4 | 0,4 | 4 | B / D | Câu về bảng và số liệu | — (chờ Q4) |
| 21 | BGE-M3 late interaction làm tầng lọc trước cross-encoder (hoãn, không loại): recall tiếng Việt gần như không đổi (MKQA 76,7 so với 76,6) nhưng có thể giảm chi phí xếp hạng lại | 2,5 | 0,4 | 3 | B / D | Chi phí xếp hạng lại | ADR-008 |

## Đã xem xét và loại hoặc hoãn

| Ý tưởng | Lý do |
|---|---|
| Lưu sẵn KV cache từng đoạn trên CPU | Ước 14–28 MB mỗi đoạn, 7–14 TB cho 500 nghìn đoạn; cần tinh chỉnh model sinh |
| Huấn luyện tiếp trên kho (EntiGraph) | Chỉ hơn RAG khoảng 2,25 điểm với khoảng 70 tỷ token sinh |
| Generative retrieval | Chưa giải được ở quy mô hàng triệu đoạn |
| Memory layers, knowledge modules | Chỉ có preprint tự công bố |
| Chấm query-likelihood lúc hỏi | Quá chậm trên CPU |
| SPLADE / ColBERT tiếng Anh zero-shot | Thua BM25 trên mọi bộ dữ liệu tiếng Việt đã thử |
| Model thưa đa ngôn ngữ của OpenSearch | Không có tiếng Việt |
| jina-colbert-v2 | Giấy phép phi thương mại |
| Embedding tĩnh (model2vec), bộ mã hóa câu hỏi 2 lớp | Mã hóa câu hỏi chỉ khoảng 0,1 giây-nhân, lợi rất nhỏ |

## Thứ tự thử rẻ (trên bộ đánh giá `M1` và máy mục tiêu)

1. `dev-unaccented` / `dev-typo` với BM25, vector, tìm lai, có và không có trường bỏ dấu (½ ngày).
2. RRF so với kết hợp tuyến tính; âm tiết so với tách từ (½ ngày).
3. Tỉ lệ trùng gần nhau (MinHash) trên mẫu kho (½ ngày).
4. QA trích đoạn tiếng Việt có sẵn trên top-1/top-3 với câu tra cứu và câu không có đáp án (1 ngày).
5. Bật/tắt giải mã suy đoán n-gram và grammar trích dẫn (1 ngày).
6. Pilot 200 tài liệu: sinh câu hỏi → trường doc2query-- + tinh chỉnh embedder 1 epoch (2–3 ngày).
7. Chưng cất reranker thầy → trò trên câu hỏi pilot (2–3 ngày).
8. Độ chính xác bộ đệm theo tỉ lệ trúng với cặp diễn đạt lại và cặp khó (1 ngày).
9. Độ phủ / độ chính xác của ngân hàng câu hỏi trên câu thật của `dev` (1 ngày).
10. Prompt câu bằng chứng so với đoạn đầy đủ: faithfulness và thời gian ra token đầu (1 ngày).

## Điều chưa biết có thể đổi thứ hạng

Tỉ lệ người dùng gõ không dấu (ý 1), tỉ lệ câu hỏi lặp lại (ý 8, 14, 17), loại tài liệu và tỉ lệ bảng (ý 18, Q4), có được dùng GPU hoặc model ngoài lúc nạp không (ý 7, 16, Q5). Chưa tìm thấy điểm RAG tiếng Việt công khai cho các LLM nhỏ; lựa chọn model sinh ở `M3` phải quyết trên `dev`. Các con số FLOPs, KV cache và thời gian sinh lúc nạp là ước lượng thứ tự độ lớn của subagent, cần đo lại.
