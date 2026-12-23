# ADR-009 — Sinh câu trả lời trên CPU: giải mã suy đoán chép từ ngữ cảnh và trích dẫn ép bằng grammar

- **Trạng thái:** Deferred (`2026-12-23`, quyết định theo ủy quyền của chủ repo). Đường sinh tại chỗ chỉ phục vụ `PRIVACY_MODE=strict` (ADR-004); mặc định gọi qua API Gateway nội bộ, trích dẫn ép bằng grammar vẫn áp dụng khi backend của gateway hỗ trợ. Chưa thử giải mã suy đoán và grammar; LLM tại chỗ 4B trên CPU 4 vCPU vẫn chậm (~167 s mỗi câu trên VM không AMX; chưa đo trên máy AMX) nên không là đường chính. **Điều kiện mở lại:** có yêu cầu `strict` thật kèm máy mục tiêu; khi đó đo TTFT và faithfulness của sinh tại chỗ.
- **Ngày:** `2026-12-20`
- **Nguồn:** [R04 — C2, C4, C5, C6](../research/04-IMPROVEMENT-IDEAS-RANKED.md), [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md)

## Bối cảnh
LLM là khoản CPU lớn nhất: model 1,7B tốn khoảng 27 giây-nhân mỗi câu theo số tự đo ngoài repo, red-team ước 20–40 (1,7B) và 45–90 (4B). Câu trả lời RAG chép nhiều cụm từ ngữ cảnh. Prompt lookup báo nhanh khoảng 2,4 lần và LLMA hơn 2 lần trên hỏi đáp dựa trên ngữ cảnh, nhưng chỉ đo trên GPU. Trích dẫn sai là rủi ro lớn nhất về độ tin cậy.

## Quyết định
1. Bộ sinh mặc định chạy giải mã suy đoán n-gram / prompt lookup (cho kết quả giống hệt ở temperature 0).
2. Dùng grammar GBNF của llama.cpp ép mỗi câu kết thúc bằng mã đoạn có trong prompt, hoặc trả câu "không tìm thấy" cố định.
3. Thí nghiệm tiếp theo đã đăng ký: tinh chỉnh kiểu RAFT model 0,6–1,7B trên câu trả lời của model thầy, để dạy bám nguồn, trích dẫn và từ chối (không phải nạp kiến thức).
4. Hoãn lưu sẵn KV cache cho từng đoạn trên CPU: ước 14–28 MB mỗi đoạn, tức 7–14 TB cho 500 nghìn đoạn, và cần tinh chỉnh model sinh.

## Hệ quả
- **Tích cực:** giảm thời gian viết và giây-nhân mà không đổi chất lượng; trích dẫn luôn hợp lệ về cú pháp.
- **Đánh đổi:** lợi ích trên CPU và khi nhiều người dùng cùng lúc chưa được đo (mức D trên CPU); grammar có thể làm câu văn cứng.

## Cổng thử trên `dev`
Token/giây và thời gian ra token đầu trên máy mục tiêu ở 1 / 8 / 32 người dùng; đầu ra giống hệt khi bật/tắt suy đoán ở temperature 0; trích dẫn hợp lệ về cú pháp 100% và tỉ lệ trích dẫn đúng đạt ngưỡng ở docs/03 §7; faithfulness không thấp hơn bản gốc.

## Cập nhật số đo (`2026-12-23`)
Chưa thử giải mã suy đoán và trích dẫn ép bằng grammar. Số liên quan: LLM tại chỗ `qwen3:4b-instruct` trên CPU 4 vCPU cần ~167 s mỗi câu (không AMX) và đúng 75% trên mẫu 50 câu `dev`; qua cổng ngoài (đo thử) đúng 80–90% ở ~6–10 s; xem [vòng 33–35](../benchmarks/2026-12-21-generation-ttft.md). Giữ `Proposed`.
