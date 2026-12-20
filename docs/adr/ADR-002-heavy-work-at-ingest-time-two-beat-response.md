# ADR-002 — Dồn việc nặng về lúc nạp tài liệu và trả lời hai nhịp

- **Trạng thái:** Accepted (`2026-12-20`, chủ repo duyệt; Q3 theo giả định thiết kế ở [STATUS.md](../../STATUS.md#3-câu-hỏi-mở-chặn-m1))
- **Ngày:** `2026-12-20`
- **Liên quan:** [R03](../research/03-CPU-SUB-SECOND-ARCHITECTURE.md), [02 — Kiến trúc](../02-ARCHITECTURE.md)

## Bối cảnh
Ràng buộc là chạy trên CPU và phản hồi dưới 1 giây. Theo R03, tìm kiếm + xếp hạng lại đến đoạn trích có dẫn nguồn ước `~250–350 ms` p95 chưa gồm fan-out và hàng đợi (sửa sau audit 2026-12-20), còn LLM viết trọn câu trả lời mất `1,5–4 s` trên CPU; bước đọc prompt là phần đắt nhất và tốc độ viết gần như không tăng sau `~16` luồng.

## Quyết định
1. **Trả lời hai nhịp:** nhịp một (mốc A, `< 0,5 s`) trả đoạn trích đúng nhất, tô đậm câu trả lời, tên tài liệu và số trang; nhịp hai stream câu trả lời LLM, hoặc trả ngay từ bộ đệm / cặp hỏi đáp soạn sẵn.
2. **Việc nặng chạy lúc nạp tài liệu:** phân tích PDF + OCR, cây mục lục, embedding tài liệu theo lô, sinh cặp hỏi đáp có trích dẫn.
3. **Đường hỏi đồng bộ** chỉ còn: bộ đệm → mã hóa câu hỏi → BM25 + vector → RRF → xếp hạng lại → mốc A. Agent đọc nhiều vòng chỉ chạy ở nhịp hai.
4. Prompt LLM chỉ gồm câu bằng chứng từ 3–5 đoạn tốt nhất. (Sửa sau audit: 3–5 đoạn đầy đủ 200–300 từ tiếng Việt ước khoảng `1,1–2,4` nghìn token, không phải `600–800`; xem ADR-008.)

## Phương án đã cân nhắc
- **Chờ LLM viết xong rồi mới trả:** không vừa 1 giây trên CPU ở bất kỳ mức quy mô nào.
- **Agent đọc theo mục lục trên đường hỏi:** nhiều lượt gọi LLM, quá chậm cho CPU.

## Hệ quả
- **Tích cực:** người dùng có bằng chứng trước khi LLM viết xong (mục tiêu dưới 1 giây, chưa đo), kể cả khi hàng đợi LLM dài.
- **Đánh đổi:** cần giao diện hai nhịp; thời gian và chi phí nạp tài liệu tăng; bộ đệm phải được xóa đúng khi tài liệu đổi.
