# ADR-008 — Reranker kiêm bộ đọc: mốc A có đoạn trả lời, đầu "có đáp án" thay bước kiểm bằng LLM

- **Trạng thái:** Deferred (`2026-12-23`, quyết định theo ủy quyền của chủ repo). Chưa thử; không ưu tiên vì xếp hạng lại hiện có cấu hình trong ngân sách độ trễ (vòng 3) và bước kiểm "đủ bằng chứng" bằng LLM không nằm trên đường mốc B. **Điều kiện mở lại:** cần thấy tỉ lệ từ chối thừa hoặc từ chối sai của LLM vượt ngưỡng ở M3 trên câu hỏi thật, hoặc cần mốc A có câu trả lời trích xuất.
- **Ngày:** `2026-12-20`
- **Nguồn:** [R04 — C1, C3, B4](../research/04-IMPROVEMENT-IDEAS-RANKED.md), Provence (ICLR 2025), [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md) (red-team M1, M6, M7)

## Bối cảnh
Xếp hạng lại là khâu đắt nhất của mốc A: red-team đo bản int8 đã tối ưu 904 ms cho 20 đoạn × 256 token trên 4 vCPU, và ước cần khoảng 48 / 240 / 2.400 nhân để giữ ~200 ms p95 ở ba mức (cho 30 đoạn × 224 token, bf16 AMX; ×1,5 nếu không có AMX). Bước kiểm "ngữ cảnh đã đủ" bằng decision model LLM tốn 0,5–2 s, làm mốc B không đạt dưới 1 giây. Mốc A hiện không có chỉ số "đúng" và không biết từ chối. Prompt LLM 3–5 đoạn đầy đủ ước 1,1–2,4 nghìn token tiếng Việt.

## Quyết định
1. Reranker (hoặc bản chưng cất nhỏ của nó) có thêm ba đầu ra: vị trí đoạn trả lời, câu bằng chứng, xác suất "có đáp án" (kiểu Provence, có tự chưng cất để giữ chất lượng xếp hạng).
2. Mốc A hiển thị đoạn trả lời ngắn và trang khi độ tin cậy ≥ ngưỡng; nếu xác suất "có đáp án" thấp thì trả "không tìm thấy".
3. Bộ định tuyến dùng độ tin cậy đoạn trả lời và xác suất "có đáp án" làm đặc trưng; bỏ decision model LLM kiểm "đủ ngữ cảnh" trừ khi đầu này kém hơn.
4. Prompt LLM dựng từ câu bằng chứng (ước 150–300 token) thay vì đoạn đầy đủ.
5. Xếp hạng lại 10–15 đoạn, mỗi đoạn ≤ 180 token; chưng cất reranker nhỏ (cỡ MiniLM đa ngôn ngữ) từ reranker lớn bằng câu hỏi của ADR-006.

## Phương án đã cân nhắc
- **Giữ reranker thuần + decision model LLM:** chậm hơn 0,5–2 s trên đường tới mốc B.
- **Late interaction (BGE-M3 multi-vector) làm tầng lọc trước cross-encoder:** hoãn, chưa loại. Recall tiếng Việt gần như không đổi (MKQA Recall@100 76,7 so với 76,6 của vector dày), nhưng mục tiêu ở đây là giảm chi phí xếp hạng lại; thử ở `M2` theo R04.

## Hệ quả
- **Tích cực:** mốc A trở thành câu trả lời có thể dùng ngay cho câu tra cứu; giảm số câu gọi LLM; prompt ngắn hơn.
- **Đánh đổi:** cần huấn luyện; cảnh báo nén ngữ cảnh có thể làm câu đúng thành sai (35,7% với một bộ nén trên HotpotQA, đồng thời 19,1% được cứu).

## Cổng thử trên `dev`
Độ đúng đoạn trả lời mốc A trên loại câu tra cứu; tỉ lệ từ chối đúng trên câu không có đáp án ≥ mốc decision model; nDCG@10 giảm ≤ 1 điểm so với reranker thường; faithfulness với prompt câu bằng chứng không thấp hơn prompt đoạn đầy đủ.

## Cập nhật số đo (`2026-12-23`)
Chưa thử đầu "có đáp án" của reranker kiêm bộ đọc. Số liên quan: đoạn top-1 chứa đáp án ở 72% câu trong phạm vi `dev`, và bộ định tuyến luật đơn giản không đạt tiêu chí (xem ADR-003). Giữ `Proposed`.
