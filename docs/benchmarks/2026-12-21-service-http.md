# Dịch vụ HTTP đầy đủ trên CPU 4 vCPU — bộ `smoke` (`2026-12-21`)

> **Không phải số của Ledger.** Câu hỏi `smoke` do model soạn ([LESSONS §2](../../LESSONS.md)); máy 4 vCPU dùng chung (có AMX), không phải máy mục tiêu (Q9); chỉ số Hit@5/MRR@5 chứ không phải Recall@20/nDCG@10. Đây là đo **qua HTTP** trên tiến trình `python -m docu.serve` với model thật (Qwen3-Embedding-0.6B bf16 + mMiniLMv2 bf16, 6 ứng viên, bỏ qua xếp hạng lại khi vector và BM25 đồng thuận). Harness: [`bench/service_load.py`](../../bench/service_load.py); tiến trình khởi động bằng `DOCU_CACHE_SIZE=0` để đo tính toán chứ không đo bộ đệm.

**Nạp tài liệu qua `POST /v1/documents`** (Docling + chia đoạn 512/64 + nhúng, chỉ mục lưu xuống đĩa): Bộ luật Lao động (94 trang, 110 đoạn) `131 s`; Luật BHXH (88 trang, 113 đoạn) `150 s`. Nạp chặn truy vấn khi đang nhúng (một luồng suy luận); chưa đo mức chặn.

## Chất lượng (96 câu có đáp án, qua HTTP)

Hit@5 `0,885`, MRR@5 `0,775`: **trùng khít** với đo offline bằng `bench/pipeline_eval.py` (cùng cấu hình), nên đường HTTP, xác thực và lọc quyền không làm đổi kết quả. Không xếp hạng lại (offline): `0,875 / 0,706`; chênh MRR@5 có xếp hạng lại `+0,068` [+0,010, +0,124] (bootstrap ghép cặp 10 000 lần).

## Độ trễ và thông lượng (vòng kín, 96 truy vấn mỗi mức)

| Client song song | QPS | p50 | p95 | lỗi |
|---|---|---|---|---|
| 1 | 4,8 | 236 ms | 274 ms | 0 |
| 2 | 5,0 | 397 ms | 527 ms | 0 |
| 4 | 4,7 | 826 ms | 1047 ms | 0 |

Thông lượng bão hòa ở **~5 QPS** (CPU là điểm nghẽn); ở mức khởi đầu 5 QPS / 50 người dùng (Q2) máy 4 vCPU không có dư địa, p95 `< 0,5 s` chỉ giữ được ở ≲ 2–3 QPS. Cần ≥ 8 vCPU hoặc hai bản sao cho 5 QPS có dư địa (chưa đo).

## Hai phát hiện khi đưa vào dịch vụ

1. **Bộ đệm làm số tải vô nghĩa.** Lần đo đầu cho `460–520 QPS` ở 2–4 client vì mọi truy vấn trùng nên trúng bộ đệm của chính dịch vụ (p50 4 ms). Đo năng lực phải tắt bộ đệm (`DOCU_CACHE_SIZE=0`) hoặc dùng truy vấn không lặp.
2. **PyTorch chậm hơn ở luồng phụ.** Điểm vào ban đầu chạy suy luận trong luồng của thread pool FastAPI: p50 `369 ms`, p95 `526 ms` với 1 client (nhúng câu hỏi 130–163 ms, xếp hạng lại 156–185 ms). Chuyển sang **một luồng suy luận chuyên dụng** sống lâu (đặt `torch.set_num_threads` trong chính luồng đó, tải và làm nóng model ở đó): p50 `236 ms`, p95 `274 ms`. Chưa rõ cơ chế (nghi mỗi luồng ngắn hạn tự dựng nhóm luồng OpenMP và nguội bộ nhớ đệm).

## Nạp tài liệu đồng thời với truy vấn

Nhúng theo lô 8 đoạn qua luồng suy luận nên truy vấn không bị chặn. Nạp lại Bộ luật Lao động (94 trang) trong khi 1 client truy vấn: truy vấn p50 `867 ms` / p95 `1841 ms` (khi rảnh: `267 / 319 ms`), 0 lỗi, Hit@5/MRR@5 không đổi `0,885 / 0,775`; việc nạp mất `235 s` (khi rảnh: `131 s`) và cho cùng `doc_id`, `index_version`. Phần lớn độ chậm là do Docling chiếm cả 4 nhân khi phân tích PDF (tiến trình riêng), không do khóa.

## Hạn chế

- Máy dùng chung, nhiễu ±20–70% giữa các lần đo; một lần chạy mỗi mức, p95 từ 96 mẫu.
- Mọi truy vấn là câu `smoke` do model soạn; không có truy vấn người dùng thật (Q12), không đo bộ đệm trúng thật.
- `/v1/answer` chưa đo với gateway thật.
