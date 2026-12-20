# ADR-004 — Tìm kiếm luôn tại chỗ; LLM viết câu trả lời tại chỗ mặc định, API chỉ khi được phép

- **Trạng thái:** Proposed (chờ chủ repo duyệt; phụ thuộc Q5 ở [STATUS.md](../../STATUS.md#3-câu-hỏi-mở-chặn-m1))
- **Ngày:** `2026-12-20`
- **Liên quan:** [R03 — LLM tại chỗ hay qua API](../research/03-CPU-SUB-SECOND-ARCHITECTURE.md#gemini-decision-của-google-và-llm-chạy-tại-chỗ-hay-qua-api), [CONVENTIONS.md §4](../../CONVENTIONS.md#4-kỷ-luật-git-bản-quyền--trung-thực-số-liệu)

## Bối cảnh
Ràng buộc "chỉ CPU" có thể đến từ chi phí hoặc từ quy định hạ tầng (chưa rõ, Q5). Gọi API LLM giải quyết bài toán số nhân CPU nhưng không tự giải quyết mốc 1 giây (token đầu tiên của Gemini 3.5 Flash-Lite là 4,47 s theo Artificial Analysis nhưng có tính thời gian suy luận; Vercel đo p50 khoảng 0,5 s; cần đo qua mạng từ Việt Nam — sửa sau audit 2026-12-20), và đưa trích đoạn tài liệu ra ngoài.

## Quyết định
1. **Tìm kiếm, xếp hạng lại và định tuyến luôn chạy tại chỗ**, để mốc A không phụ thuộc mạng ngoài và phần lớn dữ liệu không rời máy.
2. **LLM viết câu trả lời chạy tại chỗ mặc định** (llama.cpp / OpenVINO GenAI / vLLM CPU, model 1,7–4B lượng tử hóa).
3. **Adapter API LLM là tùy chọn**, tắt khi `PRIVACY_MODE=strict` (mặc định); chỉ bật khi chủ repo xác nhận tài liệu được phép gửi ra ngoài và điều khoản lưu trữ của nhà cung cấp.
4. So giá số nhân CPU cho LLM với GPU hoặc API **trước `M1`** (Q9). Red-team ước ở mức vừa và lớn, sinh câu trả lời trên CPU đắt hơn khoảng 5–15 lần so với dùng vài GPU nhỏ (L4), theo giá on-demand AWS; nếu "chỉ CPU" không phải quy định, nên cân nhắc GPU cho riêng phần LLM.

## Phương án đã cân nhắc
- **LLM qua API cho mọi câu:** rẻ ở tải thấp, nhưng dữ liệu rời máy và TTFT phụ thuộc nhà cung cấp.
- **LLM trên GPU riêng:** hợp mức vừa/lớn nếu "chỉ CPU" là do chi phí chứ không do quy định; để mở tới khi có Q5.

## Hệ quả
- **Tích cực:** mặc định an toàn về dữ liệu; mốc A không phụ thuộc mạng ngoài.
- **Đánh đổi:** ở mức vừa/lớn, LLM tại chỗ trên CPU là khoản chi phí lớn nhất; quyết định cuối chờ Q2 và Q5.
