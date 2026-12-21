# Thí nghiệm xếp hạng lại và nhúng trên CPU 4 vCPU (`2026-12-21`)

> **Không phải số của Ledger.** Câu hỏi do model soạn ([LESSONS §2](../../LESSONS.md)), máy 4 vCPU dùng chung (có AMX, nhiễu ±20–70% giữa các lần đo), chỉ số Hit@5/MRR@5 chứ không phải Recall@20/nDCG@10. **Các lần thử ở đây được chỉnh trực tiếp trên bộ `smoke`**; bộ `dev` thật chưa có nên ngân sách "tối đa ba vòng" của [docs/03 §4](../03-EVALUATION-AND-BENCHMARKS.md#4-quy-tắc-đóng-băng) chưa bị dùng, nhưng cấu hình chọn ở đây phải được xác nhận lại trên `dev` thật (hoặc `held-out` đúng một lần) trước khi tin. Script: [bench/experiments/](../../bench/experiments/README.md). Mọi dòng dưới đây: 96 câu có đáp án, đoạn Docling 512/64, ứng viên là top-N của RRF (vector 50 + BM25 50).

**Mục tiêu đặt ra:** p95 xếp hạng lại ≤ 250 ms; p95 toàn bộ mốc A < 500 ms; Hit@5 và MRR@5 không thấp hơn khi không xếp hạng lại.

## Vòng 1 — `bge-reranker-v2-m3` (568M), bf16/AMX

Không xếp hạng lại (Ollama): Hit@5 `0,854`, MRR@5 `0,692`. Trần Hit khi chỉ xét top-N của RRF: top-5 `0,854`, top-10 `0,917`, top-20 `0,958`, top-50 `0,990`.

| `max_length` | N | Hit@5 | MRR@5 | p50 | p95 |
|---|---|---|---|---|---|
| 256 | 5 | 0,854 | 0,724 | 393 ms | 445 ms |
| 256 | 10 | 0,823 | 0,718 | 933 ms | 1062 ms |
| 256 | 20 | 0,823 | 0,732 | 1711 ms | 1990 ms |
| 512 | 5 | 0,854 | 0,826 | 914 ms | 1029 ms |
| 512 | 10 | 0,917 | 0,865 | 1793 ms | 1997 ms |
| 512 | 20 | **0,958** | **0,894** | 3453 ms | 4115 ms |

Cắt 256 token làm hỏng độ chính xác (đoạn dài, đáp án nằm sau); 512 token chính xác nhất nhưng chậm gấp 7–14 lần ngân sách. **Loại.**

## Vòng 2 — reranker đa ngôn ngữ nhỏ hơn (bf16, 512 token)

| Mô hình | N | Hit@5 | MRR@5 | p50 | p95 |
|---|---|---|---|---|---|
| `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (118M) | 10 | 0,875 | 0,779 | 255 ms | 296 ms |
| cùng | 20 | 0,906 | 0,778 | 474 ms | 545 ms |
| `BAAI/bge-reranker-base` (278M) | 10 | 0,917 | 0,835 | 554 ms | 624 ms |
| cùng | 20 | 0,917 | 0,851 | 1121 ms | 1239 ms |

Chưa thử `jina-reranker-v2-base-multilingual` (cần `trust_remote_code`, giấy phép phi thương mại) và `ViRanker` (568M, cùng cỡ vòng 1).

## Vòng 3 — tinh chỉnh `mmarco-mMiniLMv2` (bf16 trừ khi ghi khác)

| Biến thể | N | Hit@5 | MRR@5 | p50 | p95 |
|---|---|---|---|---|---|
| 512 token, batch 16 | 6 | 0,865 | 0,770 | 128 ms | 142 ms |
| 512 token, batch 16 | 8 | 0,885 | 0,789 | 174 ms | 191 ms |
| 512 token, batch 4 | 10 | 0,875 | 0,779 | 233 ms | 262 ms |
| 384 token | 6–12 | 0,833–0,854 | 0,708–0,719 | 109–178 ms | 142–325 ms |
| int8 động, 512 token | 10 | 0,885 | 0,723 | 507 ms | 582 ms |

384 token và int8 đều **xấu hơn** bf16 512 token (chậm hơn hoặc kém chính xác hơn).

## Vòng 4 — đưa vào pipeline đầy đủ: phát hiện nhiễu từ Ollama

Ghép nhúng bằng Ollama + RRF + `mmarco-mMiniLMv2` bf16 512 token:

| N | Hit@5 | MRR@5 | nhúng+vector+BM25+RRF p95 | xếp hạng lại p95 | **tổng p95** |
|---|---|---|---|---|---|
| 8 | 0,885 | 0,789 | 153 ms | 357 ms | 484 ms |
| 6 | 0,865 | 0,770 | 138–142 ms | 272–302 ms | 390–421 ms |

Bước xếp hạng lại chậm gấp ~2 lần so với đo rời (6 ứng viên: 128 → ~255 ms). Kiểm chứng: khi vector câu hỏi được nhớ sẵn (không có lệnh Ollama xen giữa), xếp hạng lại về `130 ms` p50 / `144 ms` p95. Kết luận: **tiến trình Ollama dùng chung 4 nhân làm chậm bước kế tiếp**; chưa xác định cơ chế (tranh chấp luồng hay trạng thái AMX/cache).

## Vòng 5 — nhúng ngay trong tiến trình (`Qwen/Qwen3-Embedding-0.6B`, bf16), `mmarco-mMiniLMv2` N=6

Cả đoạn lẫn câu hỏi nhúng lại bằng mô hình này (cùng không gian vector); nhúng 223 đoạn mất 115 s.

| Cấu hình | Hit@5 | MRR@5 | truy xuất p95 | xếp hạng lại p95 | **tổng p95** |
|---|---|---|---|---|---|
| Không xếp hạng lại | 0,875 | 0,706 | 95 ms | — | 95 ms |
| **Xếp hạng lại N=6** | **0,885** | **0,781** | 107 ms | **161 ms** | **267 ms** |

## Kết luận

Đạt cả ba mục tiêu trên bộ `smoke` ở máy này: xếp hạng lại p95 `161 ms` (≤ 250 ms), tổng mốc A p95 `267 ms` (< 500 ms), Hit@5/MRR@5 `0,885/0,781` so với `0,875/0,706` khi không xếp hạng lại.

Hạn chế khi diễn giải:
1. **Cải thiện Hit@5 chỉ là 1 câu** (84 → 85 trên 96); không có khoảng tin cậy. Cải thiện MRR@5 (+0,075) rõ hơn nhưng cũng chưa kiểm bootstrap ghép cặp. Không kết luận "tốt hơn" cho tới khi kiểm trên `dev` thật.
2. Cấu hình chọn theo bộ `smoke` do model soạn; có thể quá khớp với bộ này.
3. Số đo trên VM 4 vCPU dùng chung, nhiễu lớn; p95 từ 96 mẫu (2 lần đo mỗi câu, lấy nhanh nhất).
4. Đổi bộ nhúng từ `qwen3-embedding:0.6b` (Ollama, lượng tử hóa GGUF) sang bản bf16 trong tiến trình làm thay đổi cả baseline; so sánh chặt với docs-qa phải nêu rõ.
5. Giấy phép: `mmarco-mMiniLMv2` và `Qwen3-Embedding-0.6B` cần xác nhận trên model card trước khi dùng thương mại (Q10); chưa kiểm.
6. Chưa thử: ONNX/OpenVINO, bf16+int8 kết hợp, chia đoạn nhỏ hơn, bộ định tuyến bỏ qua xếp hạng lại khi RRF chắc chắn (M4).
