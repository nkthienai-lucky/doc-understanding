# ADR-007 — Chuẩn hóa tiếng Việt, tìm kiếm không phân biệt dấu và cắt bớt âm tiết phổ biến

- **Trạng thái:** Accepted (`2026-12-20`, chủ repo duyệt)
- **Ngày:** `2026-12-20`
- **Nguồn:** [R04 — B1, B2, B3](../research/04-IMPROVEMENT-IDEAS-RANKED.md), [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md) (red-team C3, M9; nhất quán: thiếu đặc tả chuẩn hóa)

## Bối cảnh
Bản M0 không xử lý câu gõ không dấu, gõ sai, mã cũ (TCVN3/VNI) hay vị trí dấu thanh khác nhau. Một nghiên cứu tìm kiếm tiếng Việt (EACL 2026 Findings) nêu thiếu dấu và gõ sai là nguồn lỗi chính (mức C, chưa biết tỉ lệ người dùng gõ không dấu). Red-team đo BM25 âm tiết trên kho Zipf giả lập: 36,4 ms p50 cho 1 triệu đoạn, một luồng, chi phí tăng theo cỡ kho vì âm tiết phổ biến có mặt ở gần như mọi đoạn; bỏ unigram phổ biến (giữ trong bigram) nhanh gấp khoảng 3 lần. Trên mười bộ dữ liệu tiếng Việt, kết hợp BM25 và vector có trọng số tốt hơn từng cái, trọng số vector tốt nhất khoảng 0,6–0,8 (mức B).

## Quyết định
1. Chuẩn hóa lúc nạp và lúc hỏi: NFC, thống nhất vị trí dấu thanh, chuyển mã TCVN3/VNI, sửa lỗi gõ Telex/VNI phổ biến.
2. BM25 hai trường: âm tiết + cặp âm tiết **có dấu** và **bỏ dấu**; phát hiện câu hỏi gõ không dấu và đổi trọng số trường.
3. Bỏ unigram quá phổ biến **lúc hỏi** (vẫn giữ trong chỉ mục và trong bigram, để câu một âm tiết không hỏng); ngưỡng chọn trên `dev`.
4. Thử thêm khôi phục dấu trước khi mã hóa vector cho câu gõ không dấu.
5. Chọn giữa RRF và kết hợp tuyến tính có trọng số trên `dev`.
6. Trường tách từ (RDRsegmenter/VnCoreNLP) chỉ thêm nếu thí nghiệm so sánh cho thấy hơn.

## Hệ quả
- **Tích cực:** rẻ, làm được ngay ở `M1`; giảm chi phí BM25 ở kho lớn.
- **Đánh đổi:** chỉ mục lớn hơn (hai trường); cần xử lý riêng câu hỏi chỉ gồm âm tiết phổ biến.

## Cổng thử trên `dev`
Trên `dev-unaccented`, Recall@20 của tìm lai đạt ít nhất 90% so với câu có dấu; không giảm trên `dev` có dấu; p50 BM25 mỗi 1 triệu đoạn được ghi vào Ledger.

## Cập nhật bằng chứng (`2026-12-21`)

Đo trên bộ `smoke` và bộ câu hỏi diễn đạt lại ([vòng 16](../benchmarks/2026-12-21-m1-rerank-experiments.md)): với bộ nhúng đa ngôn ngữ, **bỏ dấu trước khi nhúng làm hại** tìm kiếm ngữ nghĩa (Hit@5 diễn đạt lại 0,18 so với 0,74 khi giữ dấu cùng Qwen3-Embedding). Hướng "không phân biệt dấu" nên thực hiện ở tầng từ vựng (BM25 đã lập chỉ mục cả dạng có dấu và không dấu) chứ không phải ở bộ nhúng; câu hỏi gõ không dấu vẫn được BM25 phục vụ. Đã đo câu không dấu ([vòng 17](../benchmarks/2026-12-21-m1-rerank-experiments.md)): không xử lý thì vector sụp đổ (Hit@5 0,29 / 0,07), nên mã **khôi phục dấu** từ thống kê kho trước khi nhúng và dùng trọng số lai riêng, đưa Hit@5 lên 0,96 (bộ gốc) và 0,56 (bộ diễn đạt lại); ADR giữ nguyên trạng thái `Accepted`, số trên `dev-unaccented` thật vẫn cần.

**Cập nhật `2026-12-22` ([vòng 28](../benchmarks/2026-12-21-m1-rerank-experiments.md)):** trọng số tần suất từ của bộ khôi phục dấu đổi từ 0,3 lên 1,5 (độ chính xác theo từ 0,693 → 0,830; MRR@5 câu diễn đạt lại gõ không dấu 0,386 → 0,512, dMRR +0,126 [+0,055; +0,197]); kiểm tổng quát hóa trên văn bản chưa thấy cho cùng cực đại. Các số ở vòng 17 là của trọng số cũ.
