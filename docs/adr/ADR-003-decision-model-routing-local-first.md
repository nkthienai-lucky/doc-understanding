# ADR-003 — Bộ định tuyến bằng model quyết định chạy tại chỗ, LightGBM trước

- **Trạng thái:** Proposed (chờ chủ repo duyệt)
- **Ngày:** `2026-12-20`
- **Liên quan:** [R03 — Kết hợp model quyết định](../research/03-CPU-SUB-SECOND-ARCHITECTURE.md#kết-hợp-model-quyết-định), [02 — Kiến trúc §5](../02-ARCHITECTURE.md#5-bộ-định-tuyến-và-model-quyết-định)

## Bối cảnh
LLM chiếm phần lớn số nhân CPU (ước 5–10 lần toàn bộ phần tìm kiếm). "Model quyết định" có hai nghĩa: (a) decision model kiểu mới 2026 (LLM đọc một lượt, trả xác suất cho lựa chọn định sẵn; Gemini Decision thuộc loại này nhưng chỉ có qua API), (b) cây quyết định / boosting (LightGBM, XGBoost, LambdaMART) trên đặc trưng số.

## Quyết định
1. **Quyết định "có cần gọi LLM không"** dùng LightGBM trên đặc trưng số (điểm reranker, độ chênh đoạn 1–2, loại câu hỏi) làm mặc định; decision model LLM 0,6–1,7B chỉ thử khi đặc trưng số không đủ.
2. **Lọc 200 ứng viên còn 20 trước reranker** bằng LambdaMART khi đã có dữ liệu nhãn.
3. **Kiểm "ngữ cảnh đã đủ chưa"** bằng decision model nhỏ, chỉ trên đường có gọi LLM.
4. **Chấm từng đoạn** để reranker làm, không dùng decision model LLM (20 đoạn × 200 token mất vài giây trên CPU).
5. Mọi bộ định tuyến phải được so với một **luật đơn giản** trên cùng bộ câu hỏi; không bật nếu không hơn.
6. **Không** dùng Gemini Decision trên đường hỏi mặc định (thêm `120–170 ms` cộng đường mạng, dữ liệu rời máy); chỉ cân nhắc khi Q5 cho phép gửi dữ liệu ra ngoài và luật cần hiểu nghĩa câu hỏi.

## Phương án đã cân nhắc
- **Decision model LLM cho mọi quyết định:** prompt 64 token đã tốn `~84–235 ms` trên 4 vCPU (tự đo ngoài repo).
- **Bộ định tuyến thương mại:** một nghiên cứu 2026 thấy sáu bộ định tuyến thương mại không hơn chia ngẫu nhiên giữa hai model chọn kỹ.
- **Decision Transformer / agent RL:** không hợp mục tiêu dưới 1 giây trên CPU.

## Hệ quả
- **Tích cực:** LightGBM tốn `~0,02 ms`; mỗi câu không gọi LLM bớt `10–25` giây-nhân.
- **Đánh đổi:** cần dữ liệu có nhãn; câu cần tổng hợp có thể bị trả bằng đoạn trích nếu ngưỡng sai, nên đặt ngưỡng thận trọng.
