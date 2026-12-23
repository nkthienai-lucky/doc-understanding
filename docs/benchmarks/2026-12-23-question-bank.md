# Ngân hàng câu hỏi như một kênh tìm kiếm (ADR-006, issue #60)

## Đăng ký trước (`2026-12-23`)

- **Câu hỏi:** thêm kênh thứ ba vào RRF, xếp đoạn theo cosine tốt nhất giữa câu hỏi người dùng và các câu hỏi do LLM sinh cho đoạn đó (3 câu/đoạn, `docu.synth` kiểm bằng chứng chép nguyên văn), có cải thiện MRR@5 của truy xuất lai mặc định không?
- **Cấu hình (một cấu hình duy nhất, không quét):** `bench.qbank_eval generate --per-chunk 3` với bộ sinh `subq-savant-1.4:free` qua cổng ngoài (đo thử, chỉ dữ liệu công khai, ngoại lệ ADR-004 theo chỉ đạo của chủ repo); `evaluate --bank-weight 1.0` trên 125 câu `dev` trong phạm vi; kênh nền giữ trọng số mặc định (vector 2,0 / BM25 0,5, `rrf_k` 10). Câu hỏi sinh **không** vào `dev`/`held-out`.
- **Tiêu chí chấp nhận (đăng ký trước):** ΔMRR@5 ≥ **+0,01** và khoảng tin cậy 95% (bootstrap ghép cặp) **loại trừ 0**. Nếu đạt: đưa kênh vào mã dịch vụ như tùy chọn tắt mặc định (nạp ngân hàng khi nạp tài liệu) ở PR sau; nếu không đạt: ghi kết quả âm, không thêm vào mã dịch vụ.
- Chỉ dùng `dev`; không chạy `held-out`.
