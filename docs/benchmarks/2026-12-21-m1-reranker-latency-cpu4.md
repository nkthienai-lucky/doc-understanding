# Độ trễ xếp hạng lại `bge-reranker-v2-m3` trên CPU 4 nhân (`2026-12-21`)

> **Không phải số của Ledger.** Đo thô trên máy 4 nhân không phải máy mục tiêu (Q9); CPU **có** AMX (`amx_bf16`, `amx_int8`) và AVX-512, chỉ có 4 vCPU; dùng 50 trang văn bản luật cắt ~380 từ làm đoạn giả (độ dài tương đương đoạn 512 token), một câu hỏi cố định, 4 luồng `torch`, `batch_size=16`, lấy lần nhanh nhất trong 2 lần sau khởi động. Chưa đo độ chính xác của từng phương án. Script ở thư mục tạm của phiên, không commit.

| Phương án | 10 ứng viên | 20 ứng viên | 50 ứng viên |
|---|---|---|---|
| fp32, `max_length=512` (mặc định docs-qa) | 8,3 s | 14,9 s | 37,0 s |
| fp32, `max_length=256` | 4,2 s | 7,1 s | — |
| int8 động (`quantize_dynamic`), `max_length=512` | 4,8 s | 8,2 s | 21,6 s |
| int8 động, `max_length=256` | 2,0 s | 3,7 s | — |
| **bf16 (AMX)**, `max_length=512` | 2,0 s | 4,1 s | 9,3 s |
| **bf16 (AMX)**, `max_length=256` | **0,83 s** | 1,7 s | — |

## Kết luận

- Độ trễ gần tuyến tính theo số ứng viên và độ dài đầu vào. Lần đo trước (~48 s mỗi truy vấn) là 50 ứng viên, fp32, 512 token.
- **bf16 trên AMX là phương án tốt nhất ở đây** (~4 lần nhanh hơn fp32, hơn cả int8 động của `torch`). Tốt nhất đo được: bf16, 256 token, 10 ứng viên = **0,83 s**, vẫn **~3,3 lần ngân sách `≤ 250 ms`** ([STATUS M2](../../STATUS.md)) trên 4 vCPU. Máy mục tiêu nhiều nhân hơn sẽ nhanh hơn nhưng chưa đo; chưa thử kết hợp bf16 + int8 hay ONNX.
- Cắt `max_length` xuống 256 có thể cắt mất phần chứa đáp án của đoạn dài; bf16/int8 có thể đổi thứ hạng. **Chưa biết** các thay đổi này giảm bao nhiêu Hit@5/MRR@5; cần đo trên toàn bộ câu có đáp án trước khi chọn.
- Ghi chú sửa: bản đầu của tài liệu này (cùng ngày) ghi nhầm CPU không có AMX; đã đọc lại `/proc/cpuinfo` và sửa.
