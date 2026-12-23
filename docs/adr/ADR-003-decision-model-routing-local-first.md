# ADR-003 — Bộ định tuyến bằng model quyết định chạy tại chỗ, LightGBM trước

- **Trạng thái:** Deferred (`2026-12-23`, quyết định theo ủy quyền của chủ repo; xem "Cập nhật số đo"). **Điều kiện mở lại:** có ≥ 500 câu hỏi thật có nhãn "cần LLM / không cần" từ đợt dùng thử (Q12). Trước đó mặc định không có bộ định tuyến: `/v1/answer` luôn gọi LLM, bộ đệm câu trả lời cắt gọi cho câu lặp.
- **Ngày:** `2026-12-20`
- **Liên quan:** [R03 — Kết hợp model quyết định](../research/03-CPU-SUB-SECOND-ARCHITECTURE.md#kết-hợp-model-quyết-định), [02 — Kiến trúc §5](../02-ARCHITECTURE.md#5-bộ-định-tuyến-và-model-quyết-định)

## Bối cảnh
LLM chiếm phần lớn số nhân CPU (ước 3–7 lần toàn bộ phần tìm kiếm theo bảng của R03; sửa sau audit 2026-12-20). "Model quyết định" có hai nghĩa: (a) decision model kiểu mới 2026 (LLM đọc một lượt, trả xác suất cho lựa chọn định sẵn; Gemini Decision thuộc loại này nhưng chỉ có qua API), (b) cây quyết định / boosting (LightGBM, XGBoost, LambdaMART) trên đặc trưng số.

## Quyết định
1. **Quyết định "có cần gọi LLM không"** mặc định là luật đơn giản; LightGBM trên đặc trưng số (điểm reranker, độ chênh đoạn 1–2, loại câu hỏi, đầu ra của ADR-008) chỉ bật khi hơn luật (điểm 5); decision model LLM 0,6–1,7B chỉ thử khi đặc trưng số không đủ.
2. **Lọc 200 ứng viên còn 10–15 trước reranker** (ADR-008) bằng LambdaMART khi đã có dữ liệu nhãn.
3. **Kiểm "ngữ cảnh đã đủ chưa"** ưu tiên dùng đầu "có đáp án" của reranker-reader (ADR-008); decision model nhỏ chỉ dùng nếu đầu đó kém hơn, và chỉ trên đường có gọi LLM.
4. **Chấm từng đoạn** để reranker làm, không dùng decision model LLM (20 đoạn × 200 token mất khoảng 9–17 giây trên 4 vCPU theo tốc độ đọc prompt tự đo).
5. Mọi bộ định tuyến phải được so với một **luật đơn giản** trên cùng bộ câu hỏi; không bật nếu không hơn.
6. **Không** dùng Gemini Decision trên đường hỏi mặc định (thêm `120–170 ms` cộng đường mạng, dữ liệu rời máy); Q5 đã cho phép gửi qua API Gateway nội bộ (ADR-004), nhưng chỉ cân nhắc khi luật cần hiểu nghĩa câu hỏi và số đo `M2` cho thấy đáng thêm độ trễ đó.

## Phương án đã cân nhắc
- **Decision model LLM cho mọi quyết định:** prompt 64 token đã tốn `~84–235 ms` trên 4 vCPU (tự đo ngoài repo).
- **Bộ định tuyến thương mại:** một nghiên cứu 2026 thấy sáu bộ định tuyến thương mại không hơn chia ngẫu nhiên giữa hai model chọn kỹ.
- **Decision Transformer / agent RL:** không hợp mục tiêu dưới 1 giây trên CPU.

## Hệ quả
- **Tích cực:** LightGBM tốn `~0,02 ms`; mỗi câu không gọi LLM bớt khoảng `27` giây-nhân với model `1,7B` (theo số tự đo; bản trước ghi `10–25`). Nhãn huấn luyện lấy từ tập `train` và câu hỏi sinh tại lúc nạp (ADR-006), không lấy từ `dev`.
- **Đánh đổi:** cần dữ liệu có nhãn; câu cần tổng hợp có thể bị trả bằng đoạn trích nếu ngưỡng sai, nên đặt ngưỡng thận trọng.

## Cập nhật số đo (`2026-12-23`)
Router học (LightGBM) chưa thử vì thiếu nhãn. Luật đơn giản "đồng ý hai nhánh + cosine top-1" cho dừng 16,5% và dừng sai 8,2% trên `dev` (kiểm chéo), **không đạt** tiêu chí đăng ký trước (≥ 20% và ≤ 7%): xem [nhật ký](../benchmarks/2026-12-22-dev-tuning-rounds.md). Chưa đủ bằng chứng để chấp nhận hay bác bỏ; giữ `Proposed`.
