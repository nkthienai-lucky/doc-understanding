# ADR-006 — Sinh câu hỏi tại lúc nạp tài liệu, dùng cho năm việc

- **Trạng thái:** Rejected cho kênh "ngân hàng câu hỏi như kênh tìm kiếm" (`2026-12-23`, quyết định theo ủy quyền của chủ repo: thử nghiệm đăng ký trước không đạt, xem "Cập nhật số đo"); các việc còn lại của ADR (tinh chỉnh embedder/reranker theo kho, nhãn giả cho bộ định tuyến, chưng cất) **Deferred** tới khi có câu hỏi thật. Q5 đã chốt `2026-12-20`: được gọi model qua API Gateway nội bộ lúc nạp, theo ADR-004. **Điều kiện mở lại:** ≥ 3 000 câu hỏi sinh bởi LLM mạnh hơn (hoặc câu hỏi thật làm nhãn) và kho ≥ 10 000 đoạn, đo lại ΔMRR@5 với khoảng tin cậy loại trừ 0.
- **Ngày:** `2026-12-20`
- **Nguồn:** [R04 — A1, A2, A3, B4](../research/04-IMPROVEMENT-IDEAS-RANKED.md), [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md)

## Bối cảnh
Bản M0 sinh cặp hỏi đáp lúc nạp nhưng chỉ dùng làm bộ đệm. Đồng thời bộ định tuyến (ADR-003) và LambdaMART cần nhãn mà chưa có nguồn, và chưa có dữ liệu tiếng Việt để tinh chỉnh embedder/reranker. Bằng chứng tiếng Anh: GPL báo tinh chỉnh từ câu hỏi sinh giúp tới +9,3 nDCG@10; doc2query-- (lọc câu hỏi sinh) tốt hơn tới 16% và chỉ mục nhỏ hơn 33% so với không lọc (mức A, tiếng Anh).

## Quyết định
1. Lúc nạp, sinh 3–10 câu hỏi tiếng Việt mỗi đoạn kèm câu trả lời ngắn và câu nguồn, lọc bằng reranker (kiểu doc2query--), lưu kèm nguồn gốc và `doc_version`. Ở mức vừa/lớn chỉ sinh cho một mẫu phân tầng.
2. Một lần sinh, năm việc: (a) trường mở rộng cho BM25, (b) ngân hàng câu hỏi như một kênh tìm kiếm riêng (kiểu PAQ/RePAQ), (c) tinh chỉnh embedder và reranker theo kho, (d) điểm của reranker lớn làm thầy cho reranker nhỏ chưng cất, (e) nhãn giả cho bộ định tuyến và LambdaMART.
3. Câu trả lời trong ngân hàng phải qua kiểm tra bám nguồn trước khi được phục vụ.
4. Câu hỏi sinh **không bao giờ** vào `dev` hay `held-out`.

## Phương án đã cân nhắc
- **Chỉ dùng làm bộ đệm (bản M0):** bỏ phí phần lợi lớn nhất về chất lượng.
- **Huấn luyện tiếp model trên kho (EntiGraph):** chỉ hơn RAG khoảng 2,25 điểm với khoảng 70 tỷ token sinh; loại.

## Hệ quả
- **Tích cực:** nâng trần chất lượng, cấp nhãn cho bộ định tuyến, mở đường cho reranker chưng cất (ADR-008).
- **Đánh đổi:** tốn chi phí nạp: red-team ước khoảng 95 năm-nhân (model 1,7B trên CPU) chỉ cho ~10 cặp mỗi tài liệu ở mức lớn; sinh cho mọi đoạn như ở đây khoảng 0,7 năm-nhân ở mức nhỏ và hàng trăm năm-nhân ở mức lớn (ước lượng trong R04), nên cần GPU thuê theo đợt hoặc chỉ sinh cho mẫu; rủi ro câu hỏi sinh lệch với câu hỏi thật.

## Cổng thử trên `dev`
Bản pilot 200 tài liệu; embedder/reranker tinh chỉnh tăng ít nhất +3 nDCG@10 trên câu hỏi thật của `dev`.

## Cập nhật số đo (`2026-12-23`)
Kênh ngân hàng câu hỏi (658 câu hỏi sinh bởi LLM, 3 câu/đoạn, trọng số RRF 1,0) cho ΔMRR@5 +0,014 [−0,016; +0,044] trên `dev`: **không đạt** tiêu chí đăng ký trước (khoảng tin cậy chứa 0); xem [kết quả](../benchmarks/2026-12-23-question-bank.md). Việc tinh chỉnh embedder/reranker theo kho và nhãn cho bộ định tuyến chưa thử. Giữ `Proposed`; không thêm vào dịch vụ.
