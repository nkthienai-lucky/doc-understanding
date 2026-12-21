# Độ trễ xếp hạng lại `bge-reranker-v2-m3` trên CPU 4 nhân (`2026-12-21`)

> **Không phải số của Ledger.** Đo thô trên máy 4 nhân không phải máy mục tiêu (Q9), không có AMX, dùng 50 trang văn bản luật cắt ~380 từ làm đoạn giả (độ dài tương đương đoạn 512 token), một câu hỏi cố định, 4 luồng `torch`, `batch_size=16`, lấy lần nhanh nhất trong 2 lần sau khởi động. Chưa đo độ chính xác của từng phương án. Script ở thư mục tạm của phiên, không commit.

| Phương án | 10 ứng viên | 20 ứng viên | 50 ứng viên |
|---|---|---|---|
| fp32, `max_length=512` (mặc định docs-qa) | 8,3 s | 14,9 s | 37,0 s |
| fp32, `max_length=256` | 4,2 s | 7,1 s | — |
| int8 động (`quantize_dynamic`), `max_length=512` | 4,8 s | 8,2 s | 21,6 s |
| int8 động, `max_length=256` | 2,0 s | 3,7 s | — |

## Kết luận

- Độ trễ gần tuyến tính theo số ứng viên và theo độ dài đầu vào. Lần đo trước (~48 s) là 50 ứng viên, fp32, 512 token (37 s ở đây khi đo riêng bước chấm điểm; phần chênh là tải máy và đoạn dài hơn).
- Phương án nhanh nhất ở đây (int8, 256 token, 10 ứng viên) vẫn **~2 s, gấp khoảng 8 lần ngân sách `≤ 250 ms`** ([STATUS M2](../../STATUS.md)). Cross-encoder 568M tham số **không đạt ngân sách trên CPU này** dù cắt giảm; cần máy có AMX/AVX-512 (Q9), reranker nhỏ hơn, hoặc ADR-008 (reranker-reader hợp nhất).
- Cắt `max_length` xuống 256 có thể cắt mất phần chứa đáp án của đoạn dài; int8 có thể đổi thứ hạng. **Chưa biết** hai thay đổi này giảm bao nhiêu Hit@5/MRR@5; cần đo trên toàn bộ câu có đáp án trước khi chọn.
