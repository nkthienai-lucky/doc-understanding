# Ngân hàng câu hỏi như một kênh tìm kiếm (ADR-006, issue #60)

## Đăng ký trước (`2026-12-23`)

- **Câu hỏi:** thêm kênh thứ ba vào RRF, xếp đoạn theo cosine tốt nhất giữa câu hỏi người dùng và các câu hỏi do LLM sinh cho đoạn đó (3 câu/đoạn, `docu.synth` kiểm bằng chứng chép nguyên văn), có cải thiện MRR@5 của truy xuất lai mặc định không?
- **Cấu hình (một cấu hình duy nhất, không quét):** `bench.qbank_eval generate --per-chunk 3` với bộ sinh `subq-savant-1.4:free` qua cổng ngoài (đo thử, chỉ dữ liệu công khai, ngoại lệ ADR-004 theo chỉ đạo của chủ repo); `evaluate --bank-weight 1.0` trên 125 câu `dev` trong phạm vi; kênh nền giữ trọng số mặc định (vector 2,0 / BM25 0,5, `rrf_k` 10). Câu hỏi sinh **không** vào `dev`/`held-out`.
- **Tiêu chí chấp nhận (đăng ký trước):** ΔMRR@5 ≥ **+0,01** và khoảng tin cậy 95% (bootstrap ghép cặp) **loại trừ 0**. Nếu đạt: đưa kênh vào mã dịch vụ như tùy chọn tắt mặc định (nạp ngân hàng khi nạp tài liệu) ở PR sau; nếu không đạt: ghi kết quả âm, không thêm vào mã dịch vụ.
- Chỉ dùng `dev`; không chạy `held-out`.

## Kết quả (`2026-12-23`, một lần chạy, 125 câu `dev` trong phạm vi)

- Sinh ngân hàng: 223 đoạn → **658 câu hỏi** hợp lệ (3 câu/đoạn, bộ sinh `subq-savant-1.4:free`, `--max-tokens 6000`); 2 đoạn lỗi gọi, 3 câu bị loại vì bằng chứng không chép nguyên văn. Lần chạy đầu thất bại hoàn toàn vì `provider_http` từ chối `timeout` > 120 s (công cụ đã sửa thành 120 s).
- `evaluate` (tại `main` `a73a327` + sửa timeout; `summary.json` sha256 `0a34d261c955…`, `bank.jsonl` `b818c307461a…`, ngoài repo, tạm thời):

| Cấu hình | MRR@5 |
|---|---|
| lai mặc định (vector 2,0 + BM25 0,5, không khôi phục dấu / không xếp hạng lại) | 0,8483 |
| thêm kênh ngân hàng câu hỏi (trọng số 1,0) | 0,8623 |

- ΔMRR@5 = **+0,014 [−0,016; +0,044]** (bootstrap ghép cặp).
- **Theo tiêu chí đăng ký trước (Δ ≥ +0,01 **và** khoảng tin cậy loại trừ 0): KHÔNG đạt** (khoảng tin cậy chứa 0). Quyết định: không thêm kênh vào mã dịch vụ. Ước lượng điểm dương nhỏ nhưng chưa phân biệt được với nhiễu ở 125 câu; mức cải thiện lớn hơn nhiều so với 658 câu hỏi sinh bởi LLM tầng miễn phí mới là điều kiện để cân nhắc lại.
- Giới hạn: một cấu hình duy nhất (đã đăng ký), chỉ 3 câu/đoạn, kho 223 đoạn (ngân hàng càng hữu ích khi kho lớn và câu hỏi người dùng gần câu hỏi sinh ra), `dev` do model soạn (ADR-010), đường cơ sở 0,848 thấp hơn 0,852 của `pipeline_eval` vì công cụ này không dùng khôi phục dấu.
