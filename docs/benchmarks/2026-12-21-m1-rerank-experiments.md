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

## Vòng 6 — kích thước đoạn (nhúng trong tiến trình, bỏ dấu; so với 512/64 không xếp hạng lại bằng bootstrap ghép cặp 4000 lần)

| Đoạn (từ) | Số đoạn | Span nguyên vẹn | N | Hit@5 | MRR@5 | dMRR so với 512 không xếp hạng lại |
|---|---|---|---|---|---|---|
| 512/64 | 223 | 125/125 | 0 | 0,875 | 0,706 | — |
| 512/64 | 223 | 125/125 | 6 | 0,885 | 0,781 | **+0,074 [+0,015, +0,136]** |
| 256/32 | 442 | 123/125 | 0 | 0,781 | 0,637 | −0,069 [−0,145, +0,008] |
| 256/32 | 442 | 123/125 | 6 | 0,812 | 0,767 | +0,061 [−0,022, +0,139] |
| 128/24 | 879 | 112/125 | 0 | 0,708 | 0,553 | **−0,153 [−0,245, −0,063]** |
| 128/24 | 879 | 112/125 | 6 | 0,698 | 0,628 | −0,078 [−0,177, +0,017] |

Đoạn nhỏ hơn **không giúp** (một phần do span bị cắt đôi giữa hai đoạn, nên chỉ số bị thấp giả; nhưng Hit@5 cũng giảm). Giữ 512/64. Xếp hạng lại trên 512/64 cải thiện MRR@5 có ý nghĩa thống kê (CI không chứa 0).

## Vòng 7 — nhúng có dấu hay bỏ dấu (ADR-007)

| | Hit@5 | MRR@5 | dMRR so với bỏ dấu cùng N |
|---|---|---|---|
| Có dấu, không xếp hạng lại | 0,656 | 0,460 | **−0,246 [−0,334, −0,155]** |
| Có dấu, xếp hạng lại N=6 | 0,708 | 0,628 | **−0,152 [−0,251, −0,054]** |

Không phải do cắt cụt (đoạn có dấu ~509 token, bỏ dấu ~671, cả hai dưới giới hạn 1024). Với `Qwen3-Embedding-0.6B` bf16 trong tiến trình, **bỏ dấu trước khi nhúng tốt hơn rõ rệt** trên bộ này; chưa rõ cơ chế và chưa thử mô hình nhúng khác. Ủng hộ hướng bỏ dấu của ADR-007.

## Vòng 8 — phân tích 11 câu sai (xếp hạng lại N=6)

Theo loại: `fact` 4, `reasoning` 4, `rare_keyword` 2, `multi_chunk` 1 (trên 32/24/16/24 câu). Hạng của đoạn đúng trong RRF top-50: 4, 7, 7, 8, 10, 17, 19, 20, 25, 39 và một câu **không có** trong top-50. 7/11 câu có đoạn đúng ở hạng 7–25, tức ngoài 6 ứng viên được xếp hạng lại; số còn lại là lời hỏi đời thường lệch khỏi văn bản luật (ví dụ "kỳ kinh nguyệt", "đủ 22 năm"). Tăng N lên 10–20 không cải thiện ở vòng 2–3 (MRR phẳng), nên trần nằm ở khoảng cách ngữ nghĩa, không ở độ sâu xếp hạng lại; hướng đáng thử là sinh câu hỏi tại lúc nạp (ADR-006) hoặc viết lại câu hỏi.

## Vòng 9 — tải đồng thời (closed-loop 45 s, truy vấn đầy đủ, N=6)

| Song song | Luồng `torch` mỗi yêu cầu | QPS | p50 | p95 |
|---|---|---|---|---|
| 1 | 4 | 4,1 | 238 ms | 283 ms |
| 2 | 2 | 3,7 | 533 ms | 651 ms |
| 4 | 1 | 4,8 | 842 ms | 1014 ms |

Thông lượng bão hòa ~4–5 QPS: **mức khởi đầu 5 QPS (Q2) vượt sức máy 4 vCPU**; p95 `< 0,5 s` chỉ giữ được khi ≲ 50% công suất (~2 QPS). Cần ≥ 8 vCPU (hoặc hai máy) cho 5 QPS có dư địa; chưa đo máy lớn hơn. (Lần đo đầu cho p50 533 ms ở 1 luồng vì chạy trong luồng Python phụ; chạy ở luồng chính cho 238 ms.)

## Vòng 10 — bỏ qua xếp hạng lại khi chắc chắn (tái dùng kết quả đã có, không chấm lại)

| Luật bỏ qua | Bỏ qua | Hit@5 | MRR@5 | dMRR so với luôn xếp hạng lại |
|---|---|---|---|---|
| vector#1 = BM25#1 | 27/96 (28%) | 0,885 | 0,775 | −0,006 [−0,028, +0,012] |
| vector#1 = BM25#1 hoặc ≥ 2/3 đầu trùng | 36/96 (38%) | 0,896 | 0,774 | −0,007 [−0,039, +0,024] |
| biên điểm RRF (0,15 / 0,25) | 0/96 | — | — | luật không kích hoạt |

Luật đồng thuận cắt 28–38% công việc xếp hạng lại với mất mát không phân biệt được với 0 trên 96 câu (khoảng tin cậy rộng). Chưa đo tăng QPS thực tế; ước lượng ~+25–35% sức chứa.

## Vòng 11 — pilot ADR-006: sinh câu hỏi lúc nạp bằng Qwen3-1.7B cục bộ (kết quả âm tính)

Cách làm: `qwen3:1.7b` qua Ollama trên máy này (dữ liệu không rời máy, ADR-004 `strict`), 3 câu mỗi đoạn kèm câu trả lời và bằng chứng nguyên văn, kiểm bám nguồn bằng [`docu.synth`](../../src/docu/synth.py) (bằng chứng phải là chuỗi con nguyên văn của đoạn), khử trùng; ~29 s mỗi đoạn, 107 phút cho 223 đoạn. Kết quả: **292 câu, chỉ phủ 138/223 đoạn (62%)**; 85 đoạn không có câu nào qua kiểm (chủ yếu `evidence_not_verbatim`). Câu hỏi sinh nằm ngoài repo, không vào `dev`/`held-out`. Lọc doc2query--: bỏ 30% điểm cross-encoder thấp nhất (còn 205 câu). Đo cùng bộ `smoke` 96 câu, bootstrap ghép cặp so với cấu hình cơ sở cùng N:

| Biến thể | N | Hit@5 | MRR@5 | dMRR so với cơ sở [CI 95%] |
|---|---|---|---|---|
| cơ sở (vector + BM25, RRF) | 0 | 0,875 | 0,706 | — |
| BM25 mở rộng bằng câu hỏi sinh | 0 | 0,875 | 0,699 | −0,007 [−0,043, +0,025] |
| kênh ngân hàng câu hỏi (danh sách RRF thứ ba) | 0 | 0,583 | 0,443 | **−0,263 [−0,354, −0,173]** |
| mở rộng + kênh | 0 | 0,562 | 0,435 | **−0,271 [−0,364, −0,180]** |
| mở rộng + kênh, đã lọc | 0 | 0,531 | 0,370 | **−0,336 [−0,430, −0,243]** |
| cơ sở + xếp hạng lại | 6 | 0,885 | 0,781 | — |
| BM25 mở rộng | 6 | 0,906 | 0,787 | +0,006 [−0,014, +0,032] |
| kênh ngân hàng câu hỏi | 6 | 0,625 | 0,557 | **−0,224 [−0,323, −0,128]** |
| mở rộng + kênh | 6 | 0,615 | 0,543 | **−0,238 [−0,337, −0,140]** |
| mở rộng + kênh, đã lọc | 6 | 0,604 | 0,519 | **−0,262 [−0,357, −0,164]** |

**Kết luận:** với model 1,7B, sinh câu hỏi lúc nạp **không giúp**: mở rộng BM25 trung tính, kênh ngân hàng câu hỏi **làm hại** (và làm chậm ~70–100 ms ở p95). Nguyên nhân khả dĩ, chưa kiểm: nhiều câu hỏi sinh quá chung ("Bộ luật Lao động điều chỉnh những lĩnh vực nào?") nên khớp với nhiều truy vấn và kéo đoạn sai lên; lọc theo điểm với đoạn nguồn không loại được loại câu này (điểm cao nhưng không phân biệt); chỉ phủ 62% đoạn nên kênh bỏ sót. Chưa thử: model lớn hơn qua gateway (ADR-004), bộ lọc tính đặc thù (loại câu khớp nhiều đoạn), sinh bằng bối cảnh điều luật, dùng câu sinh cho việc (c)–(e) của ADR-006 (tinh chỉnh, chưng cất, nhãn bộ định tuyến). **Cổng thử của ADR-006 (tăng ≥ +3 nDCG@10 trên câu hỏi thật của `dev`) không thể đánh giá ở đây** vì chưa có `dev` thật; ADR-006 giữ `Proposed`. Không dùng kết quả này để bác ADR-006 nói chung, chỉ bác cấu hình pilot này.

## Vòng 12 — pilot ADR-006 lần 2: câu hỏi chất lượng cao do Claude soạn

Qwen3-4B cục bộ cho chất lượng tốt hơn 1,7B (mẫu 8 đoạn: 18/24 câu qua kiểm, 75%; bản `qwen3:4b` thường tự suy luận bằng văn bản và hết token trước khi ra JSON, phải dùng bản `instruct`) nhưng mất ~56 s mỗi đoạn (~3 giờ cho kho) nên bị dừng ở 18/223 đoạn. Thay bằng 8 chuyên gia Claude soạn song song (theo yêu cầu của chủ repo; văn bản luật công khai; bản dùng thật phải qua gateway theo ADR-004): **644 câu, phủ 222/223 đoạn**, mỗi câu đều qua `validate_item` (bằng chứng nguyên văn), yêu cầu câu đặc thù cho từng đoạn. Cách đo y như vòng 11 (96 câu `smoke`, bootstrap ghép cặp so với cơ sở cùng N).

| Biến thể | N | Hit@5 | MRR@5 | dMRR so với cơ sở [CI 95%] | tổng p95 |
|---|---|---|---|---|---|
| cơ sở | 0 | 0,875 | 0,706 | — | 130 ms |
| BM25 mở rộng | 0 | 0,906 | 0,718 | +0,011 [−0,028, +0,054] | 122 ms |
| kênh ngân hàng câu hỏi | 0 | 0,896 | 0,755 | +0,049 [−0,017, +0,113] | 341 ms |
| mở rộng + kênh | 0 | 0,885 | 0,754 | +0,047 [−0,025, +0,118] | 349 ms |
| mở rộng + kênh, lọc 30% điểm thấp | 0 | 0,740 | 0,617 | **−0,089 [−0,166, −0,015]** | 353 ms |
| mở rộng + kênh, lọc khứ hồi | 0 | 0,729 | 0,601 | **−0,106 [−0,188, −0,022]** | 237 ms |
| cơ sở + xếp hạng lại | 6 | 0,885 | 0,781 | — | 267 ms |
| BM25 mở rộng | 6 | 0,906 | 0,791 | +0,010 [−0,011, +0,038] | 253 ms |
| kênh ngân hàng câu hỏi | 6 | 0,906 | 0,784 | +0,003 [−0,046, +0,050] | 473 ms |
| mở rộng + kênh | 6 | 0,906 | 0,793 | +0,012 [−0,040, +0,062] | 479 ms |
| mở rộng + kênh, lọc 30% điểm thấp | 6 | 0,740 | 0,680 | **−0,101 [−0,174, −0,034]** | 483 ms |
| mở rộng + kênh, lọc khứ hồi | 6 | 0,740 | 0,674 | **−0,106 [−0,184, −0,037]** | 379 ms |

(Lọc 30% còn 451 câu; lọc khứ hồi — chỉ giữ câu mà truy xuất vector top-3 trả về đoạn nguồn — còn 309 câu.)

**Kết luận:**
1. Chất lượng câu hỏi sinh quyết định dấu của hiệu ứng: câu của 1,7B (44% qua kiểm, nhiều câu chung) làm hại (vòng 11); câu đặc thù đưa hiệu ứng về ~0 hoặc dương nhẹ.
2. **Chưa có lợi ích có ý nghĩa thống kê** ở bất kỳ biến thể không lọc nào (mọi CI chứa 0). Với xếp hạng lại (N=6), cả mở rộng lẫn kênh đều ~0; chỉ khi không xếp hạng lại thì kênh có xu hướng dương (+0,049) mà chưa đủ chắc.
3. **Cả hai bộ lọc làm hại rõ** (CI âm): chúng chủ yếu giữ câu về các đoạn "dễ", bỏ câu về đoạn khó, nên phần kho "khó" mất hết câu hỏi. Chưa phân tích chi tiết cơ chế; không dùng hai bộ lọc này như hiện tại.
4. Kênh ngân hàng tốn ~+200 ms (cài đặt thô: vòng lặp Python trên 644 vector; chưa tối ưu, nhưng ở N=6 vẫn đẩy tổng p95 lên ~475 ms, sát ngưỡng 500 ms).
5. **Thiên lệch cùng họ model:** câu hỏi sinh và bộ `smoke` đều do Claude soạn, nên có thể có "tương hợp phong cách" thổi phồng kết quả; dù vậy không thấy lợi ích có ý nghĩa. Cổng thử của ADR-006 (≥ +3 nDCG@10 trên câu hỏi thật của `dev`) vẫn không đánh giá được; ADR-006 giữ `Proposed`. Việc (c)–(e) của ADR-006 (tinh chỉnh, chưng cất, nhãn bộ định tuyến) chưa thử.

## Vòng 13 — bộ lọc theo độ phủ (`docu.synth.filter_per_chunk`) và độ trễ của kênh ngân hàng

Bộ lọc mới giữ tối đa k câu "tốt nhất" mỗi đoạn (tốt nhất = hạng khứ hồi của đoạn nguồn thấp nhất; không đoạn nào mất hết câu). Hạng khứ hồi của 644 câu: 183 câu đúng hạng 1, 309 trong top-3, 45 không tìm thấy trong top-50. So với cơ sở cùng N (96 câu `smoke`, bootstrap ghép cặp):

| Bộ câu hỏi dùng | Số câu | N | Hit@5 | MRR@5 | dMRR [CI 95%] |
|---|---|---|---|---|---|
| tất cả (kênh ngân hàng) | 644 | 0 | 0,896 | 0,755 | +0,049 [−0,017, +0,113] |
| 2 câu tốt nhất/đoạn | 442 | 0 | 0,896 | 0,706 | −0,001 [−0,068, +0,059] |
| 1 câu tốt nhất/đoạn | 222 | 0 | 0,802 | 0,622 | **−0,084 [−0,155, −0,018]** |
| tất cả | 644 | 6 | 0,906 | 0,784 | +0,003 [−0,046, +0,050] |
| 2 câu tốt nhất/đoạn | 442 | 6 | 0,896 | 0,787 | +0,006 [−0,050, +0,058] |
| 1 câu tốt nhất/đoạn | 222 | 6 | 0,802 | 0,728 | −0,052 [−0,124, +0,014] |

Lọc theo độ phủ không làm hại như lọc toàn cục ở vòng 12 khi giữ ≥ 2 câu/đoạn (trung tính), nhưng **không cải thiện**; giữ 1 câu/đoạn hại. Nhiều câu hơn mỗi đoạn (độ dư thừa) có giá trị hơn việc chọn câu "tốt". Không bộ lọc nào đáng dùng trên dữ liệu này.

**Độ trễ kênh ngân hàng.** Cài đặt đầu nhúng câu hỏi hai lần (một lần trong truy xuất vector — đã bỏ dấu — và một lần cho kênh, khóa nhớ khác nên trượt). Sau khi sửa khóa nhớ theo dạng đã chuẩn hóa: kênh ngân hàng thêm **~+95 ms (N=0) / ~+110 ms (N=6)** so với cơ sở (tổng p95 228 ms / 382 ms, so với 122 / 270 ms của cơ sở) thay vì ~+210 ms. Phần ~100 ms còn lại chưa tìm ra nguyên nhân (phép nhân ma trận 644×1024 và `np.maximum.at` đều nhỏ; nghi tranh chấp luồng giữa BLAS của `numpy` và `torch`, chưa kiểm).

## Vòng 14 — hợp nhất điểm reranker với vị trí RRF (`rank_prior_weight`)

Thay vì sắp xếp thuần theo điểm reranker, tổng điểm mỗi ứng viên là `z(điểm reranker) − w · i/(n−1)`, với `i` là hạng trong danh sách RRF (0 = tốt nhất). Cache điểm reranker của 12 ứng viên mỗi câu một lần rồi mô phỏng offline ([`bench/experiments/lab5.py`, `sim5.py`](../../bench/experiments/README.md)). Cơ sở: xếp hạng lại 6 ứng viên, có luật bỏ qua (Hit@5 `0,885`, MRR@5 `0,775`).

| N | w | bỏ qua khi đồng thuận | Hit@5 | MRR@5 | dMRR so với cơ sở [CI 95%] |
|---|---|---|---|---|---|
| 8 | 2,0 | không | 0,906 | 0,833 | +0,059 [+0,021, +0,101] |
| 12 | 4,0 | không | 0,906 | 0,833 | +0,058 [+0,014, +0,106] |
| 10 | 1,0 | không | 0,927 | 0,828 | +0,053 [+0,016, +0,096] |
| **8** | **2,0** | **có** | **0,906** | **0,826** | **+0,052 [+0,019, +0,091]** |
| 10 | 2,0 | có | 0,906 | 0,824 | +0,049 [+0,011, +0,093] |

**Độ lệch chọn lọc.** Đây là cấu hình tốt nhất trong 50 tổ hợp trên chính 96 câu, nên số trên lạc quan. Kiểm định chéo (chọn trên một nửa câu ngẫu nhiên, đo trên nửa còn lại, 40 lần × 2 chiều): dMRR trung bình trên nửa chưa thấy **+0,033** (5%–95% [+0,006, +0,062]), dương ở 78/80 lần. Vùng ổn định là `w ≈ 2`, 8–12 ứng viên (cấu hình được chọn nhiều nhất: (10, 2,0), (8, 2,0)). Chọn `N=8, w=2,0, có bỏ qua` để giữ lợi thế tốc độ của luật bỏ qua.

**Xác nhận đầu-cuối** bằng `bench/pipeline_eval.py` (mã của repo, cấu hình mặc định mới `rerank_n=8`, `rank_prior_weight=2.0`): không xếp hạng lại Hit@5 `0,875` / MRR@5 `0,706` (p95 121 ms); có xếp hạng lại **Hit@5 `0,906` / MRR@5 `0,826`** (p50 278 ms, p95 300 ms, xếp hạng lại 72% truy vấn); dMRR **+0,120 [+0,069, +0,172]**. Khớp mô phỏng offline.

Cảnh báo: chuẩn hóa z phóng đại mọi chênh lệch, kể cả khi điểm gần như phẳng; chưa kiểm với reranker khác. Cấu hình vẫn chọn trên bộ `smoke` do model soạn, cần xác nhận trên `dev` thật.

## Vòng 15 — trọng số RRF giữa vector và BM25 (`vector_weight`, `bm25_weight`, `rrf_k`)

Mô phỏng offline trên danh sách xếp hạng đã cache (vector top-50, BM25 top-50; [`sim_rrf.py`](../../bench/experiments/README.md)), 120 tổ hợp (`wv ∈ {0,5…3}`, `wb ∈ {0,5…2}`, `k ∈ {10, 30, 60, 100}`). Cơ sở: RRF đều (1 : 1, `k=60`), Hit@5 `0,875` / MRR@5 `0,706` (không xếp hạng lại).

| `wv : wb` | `k` | Hit@5 | MRR@5 | dMRR so với cơ sở [CI 95%] |
|---|---|---|---|---|
| 0,5 : 1,5 | 10 | 0,938 | 0,823 | +0,116 [+0,062, +0,175] |
| 0,5 : 2 | 30 | 0,927 | 0,819 | +0,112 [+0,056, +0,170] |
| 1 : 2 | 10 | 0,938 | 0,812 | +0,106 [+0,056, +0,156] |
| 0,5 : 2 | 60 | 0,917 | 0,798 | +0,092 [+0,044, +0,140] |

**Kiểm định chéo** (chọn trên nửa câu ngẫu nhiên, đo trên nửa còn lại, 80 lần): dMRR trung bình trên nửa chưa thấy **+0,106** (5%–95% [+0,063, +0,146]), **dương 80/80**. Cấu hình được chọn nhiều nhất `0,5 : 1,5`, `k=10` (tỉ lệ BM25/vector = 3).

**Cảnh báo thiên lệch:** các câu `smoke` do model soạn trực tiếp từ văn bản nên trùng từ vựng nhiều, vốn thiên vị BM25; câu hỏi thật thường diễn đạt khác văn bản. Vì vậy mặc định chọn **tỉ lệ vừa phải `1 : 2`, `k=10`** (MRR@5 0,812 so với 0,823 của tỉ lệ 3). Phải xác nhận lại trên `dev` thật; nếu `dev` ít trùng từ vựng hơn thì tỉ lệ có thể cần giảm.

**Tinh chỉnh lại xếp hạng lại sau khi đổi thứ tự ứng viên** (cache điểm reranker mới, 12 ứng viên mỗi câu; so với *chỉ RRF có trọng số 1 : 2*, Hit `0,938` / MRR `0,812`):

| N | w | bỏ qua khi đồng thuận | Hit@5 | MRR@5 | dMRR so với chỉ RRF [CI 95%] |
|---|---|---|---|---|---|
| 4 | 1,0 | có | 0,938 | 0,850 | +0,038 [−0,003, +0,082] |
| 6 | 2,0 | không | 0,948 | 0,861 | +0,049 [+0,007, +0,094] |
| **8** | **2,0** | **có** | **0,948** | **0,858** | **+0,046 [+0,003, +0,091]** |
| 10 | 4,0 | không | 0,948 | 0,867 | +0,055 [+0,014, +0,097] |

Điểm quan trọng: với trọng số RRF đúng, **xếp hạng lại thuần theo điểm reranker (cơ sở cũ) còn kém chỉ-RRF** (MRR 0,800 so với 0,823 ở tỉ lệ 3) và lợi ích của xếp hạng lại có hợp nhất điểm chỉ còn +0,04…+0,05 MRR (khoảng tin cậy sát 0). Giữ cấu hình hiện có (`rerank_n=8`, `rank_prior_weight=2`, có bỏ qua; kiểm định chéo trung bình +0,030, dương 76/80) vì nó vẫn dương có ý nghĩa; nếu cần tối đa tốc độ, tắt reranker chỉ mất ~0,05 MRR trên bộ này.

**Xác nhận đầu-cuối** (`bench/pipeline_eval.py`, cấu hình mặc định mới): không xếp hạng lại **Hit@5 `0,938` / MRR@5 `0,812`, p50 98 ms / p95 111 ms**; có xếp hạng lại **`0,948 / 0,858`**, p50 256 ms / p95 281 ms, xếp hạng lại 72% truy vấn; dMRR **+0,046 [+0,002, +0,092]**. So với cấu hình trước vòng này (không xếp hạng lại `0,875 / 0,706`; có `0,906 / 0,826`) riêng bước tìm lai tăng MRR +0,106 mà không tốn thêm độ trễ.

## Vòng 16 — đính chính: bộ nhúng, dấu và bộ câu hỏi diễn đạt lại (thay thế các kết luận của vòng 7, 14 và 15)

> **Đính chính.** Kết luận ở vòng 7 ("bỏ dấu trước khi nhúng tốt hơn có dấu", dMRR −0,25) và các tham số của vòng 14–15 (BM25 gấp đôi vector, xếp hạng lại có ích) **sai**. Nguyên nhân: `VectorRetriever` của docs-qa bỏ dấu *câu hỏi* trước khi nhúng, nên các thí nghiệm "có dấu" nhúng tài liệu có dấu nhưng câu hỏi bỏ dấu (lệch). Trên cùng bộ nhúng, phép đo nhất quán cho kết quả ngược lại. Các vòng 7, 14, 15 được giữ ở trên làm lịch sử; **không dùng các tham số đó**.

**Bộ câu hỏi diễn đạt lại.** Bộ `smoke` do model soạn từ chính văn bản nên trùng từ vựng nhiều (trùng từ nội dung trung bình 0,55–0,70 với `gold_spans`), thiên vị BM25. 96 câu in-scope được 4 chuyên gia viết lại để giữ nghĩa và bằng chứng vàng nhưng đổi từ ngữ (trùng từ nội dung trung bình còn 0,25–0,31; vài câu đến 0,45–0,56 vì buộc giữ con số/thuật ngữ). Đo trên **cả hai bộ** (orig = 96, para = 96; cả hai đều do model soạn, nên đều có thể lệch phong cách; câu thật vẫn cần `dev` thật).

**Tìm kiếm vector đơn, giữ dấu nhất quán ở tài liệu và câu hỏi** (đoạn 512/64, `eval/` như các vòng trước; [`lab12.py`](../../bench/experiments/README.md)):

| Mô hình (giấy phép) | Gốc Hit@5 / MRR@5 | Diễn đạt lại Hit@5 / MRR@5 |
|---|---|---|
| Qwen3-Embedding-0.6B, bỏ dấu (cấu hình cũ, Apache-2.0) | 0,677 / 0,456 | 0,177 / 0,073 |
| Qwen3-Embedding-0.6B, **có dấu** | 0,854 / 0,724 | 0,740 / 0,555 |
| `BAAI/bge-m3` (MIT) | 0,865 / 0,747 | 0,802 / 0,595 |
| `intfloat/multilingual-e5-large` (MIT; cắt 512 token) | 0,896 / 0,763 | 0,792 / 0,608 |
| **`AITeamVN/Vietnamese_Embedding`** (bge-m3 tinh chỉnh tiếng Việt, Apache-2.0) | **0,948 / 0,838** | **0,812 / 0,648** |

Cảnh báo: model card của `Vietnamese_Embedding` nói huấn luyện trên ~300 nghìn bộ ba tiếng Việt, nguồn không công bố và không dùng Zalo Legal 2021; không loại trừ được việc đã thấy luật lao động. `bge-m3` gốc (MIT, chưa tinh chỉnh) cho 0,80 trên bộ diễn đạt lại nên lợi thế của họ bge-m3 không chỉ do rò rỉ. Mặc định chọn `Vietnamese_Embedding`, cấu hình bằng `DOCU_EMBED_MODEL`; nên A/B với `bge-m3` trên `dev` thật. Nhúng nhanh hơn Qwen (223 đoạn: ~40–50 s so với ~70 s) và truy vấn nhanh hơn (xem p50 bên dưới). Các giá trị kiểm tra sức khỏe: nhúng bf16 và fp32 cho cosine 0,9998, nhúng đơn và theo lô khớp.

**Chia đoạn (đo lại bằng định nghĩa "liên quan" công bằng cho đoạn nhỏ: chứa phần đầu/cuối của bằng chứng).** Vector đơn Qwen bỏ dấu: đoạn 512/256/128 từ cho Hit@5 `0,688 / 0,635 / 0,635` (gốc) và `0,188 / 0,115 / 0,135` (diễn đạt lại): không phải kích thước đoạn gây ra điểm thấp (nguyên nhân là bỏ dấu); chưa đo lại kích thước đoạn với bộ nhúng đúng.

**BM25 đơn**: Hit@5 `0,938` / MRR@5 `0,815` (gốc) nhưng chỉ `0,500 / 0,290` (diễn đạt lại); quét 30 cặp `(k1, b)` không tốt hơn mặc định `(1,5; 0,75)`.

**Trọng số RRF với vector có dấu** (192 câu gộp; lưới 3×2×3 trọng số/`k`, xếp hạng lại 0–8 ứng viên, [`sim13.py`](../../bench/experiments/README.md)):

| Cấu hình | Gốc Hit@5 / MRR@5 | Diễn đạt lại Hit@5 / MRR@5 |
|---|---|---|
| chỉ vector | 0,948 / 0,838 | 0,812 / 0,648 |
| RRF 1 : 1, `k=60` | 0,958 / 0,872 | 0,760 / 0,549 |
| RRF 1 : 2, `k=10` (mặc định cũ) | 0,948 / 0,856 | 0,667 / **0,466** |
| RRF 2 : 1, `k=10` | 0,958 / 0,875 | 0,812 / 0,630 |
| **RRF 2 : 0,5, `k=10`** (mặc định mới) | **0,958 / 0,873** | **0,812 / 0,680** |

Nghiêng RRF về BM25 (cũ) làm hại bộ diễn đạt lại (MRR 0,466 so với 0,648 của riêng vector). Cấu hình mới hơn riêng vector +0,038 MRR [+0,010, +0,067] (trong mẫu); kiểm định chéo (chọn trên nửa, đo nửa kia, 60 lần) +0,016, dương 47/60: lợi ích nhỏ nhưng thật.

**Xếp hạng lại không còn giá trị** (cùng fusion 2 : 0,5): `mMiniLM` bf16, 4–8 ứng viên, có/không bỏ qua, hợp nhất điểm w=2…4: dMRR so với không xếp hạng lại từ −0,006 đến +0,005, mọi CI chứa 0, cả hai bộ. Mặc định: **tắt** (`DOCU_RERANK=1` để bật).

**Xác nhận đầu-cuối** (`bench/pipeline_eval.py`, mã của repo, cấu hình mặc định, 4 vCPU, p95 gồm nhúng câu hỏi + tìm lai):

| Bộ | Cấu hình | Hit@5 | MRR@5 | p50 / p95 |
|---|---|---|---|---|
| gốc | mặc định (không xếp hạng lại) | **0,958** | **0,871** | **43 / 50 ms** |
| gốc | + xếp hạng lại | 0,958 | 0,868 | 51 / 187 ms |
| diễn đạt lại | mặc định | **0,802** | **0,679** | **38 / 44 ms** |
| diễn đạt lại | + xếp hạng lại | 0,812 | 0,684 | 163 / 190 ms |

So với cấu hình trước vòng này: gốc MRR@5 `0,858` (p95 281 ms) → `0,871` (p95 **50 ms**); diễn đạt lại `0,303` (lai BM25-nặng; `0,400` kèm xếp hạng lại) → **`0,679`**.

## Vòng 17 — câu hỏi gõ không dấu (ADR-007) và khôi phục dấu

Với vector có dấu (vòng 16), câu gõ không dấu là một điểm mù: bản không dấu của hai bộ câu hỏi (`strip_accents` + chữ thường), qua pipeline của repo với cấu hình vòng 16 (đoạn có dấu, câu hỏi không dấu):

| | Bộ gốc không dấu Hit@5 / MRR@5 | Bộ diễn đạt lại không dấu Hit@5 / MRR@5 |
|---|---|---|
| Pipeline vòng 16 (trước khi sửa) | 0,292 / 0,159 | 0,073 / 0,031 |

Các phương án đo ([`lab14.py`, `lab15.py`, `lab16.py`](../../bench/experiments/README.md), `Vietnamese_Embedding`):

| Phương án | Gốc Hit@5 / MRR@5 | Diễn đạt lại Hit@5 / MRR@5 |
|---|---|---|
| BM25 đơn, câu có dấu | 0,938 / 0,815 | 0,500 / 0,290 |
| BM25 đơn, **câu không dấu** | 0,938 / 0,798 | 0,354 / 0,215 |
| vector, câu không dấu vs tài liệu có dấu | 0,188 / 0,111 | 0,042 / 0,031 |
| vector, **cả tài liệu và câu không dấu** (chỉ mục vector thứ hai) | 0,635 / 0,488 | 0,167 / 0,097 |
| vector, **câu không dấu được khôi phục dấu** | 0,875 / 0,731 | 0,490 / 0,321 |

Chỉ mục vector thứ hai không đáng. **Khôi phục dấu** ([`docu.accents`](../../src/docu/accents.py)): với mỗi từ, chọn dạng có dấu từng thấy trong tài liệu theo điểm đơn từ + cặp từ (Viterbi); từ đã có dấu giữ nguyên; từ chưa từng thấy giữ nguyên; thống kê cập nhật tăng dần khi nạp tài liệu (không giảm khi xóa), bảng cặp từ có giới hạn. Độ chính xác khôi phục theo từ: 0,80 (bộ gốc), 0,59 (diễn đạt lại); lỗi điển hình là từ mơ hồ trong kho nhỏ ("bao nhiêu" thành "bạo nhiều").

Trọng số lai riêng cho câu không dấu (BM25 vẫn mạnh ở đó): lưới 36 tổ hợp cho `vector 2 : BM25 1`, `k=10` (bộ gốc 0,958 / 0,813; diễn đạt lại 0,552 / 0,368) so với mặc định `2 : 0,5` (0,906 / 0,774; 0,500 / 0,371). Triển khai: câu không có chữ cái ngoài ASCII được khôi phục dấu trước khi nhúng và dùng `unaccented_bm25_weight=1,0`.

**Xác nhận đầu-cuối** (pipeline của repo, cấu hình mặc định mới, 4 vCPU):

| Bộ | Hit@5 | MRR@5 | p50 / p95 |
|---|---|---|---|
| gốc không dấu | **0,958** | **0,798** | 49 / 57 ms |
| diễn đạt lại không dấu | **0,562** | **0,375** | 45 / 51 ms |

(từ 0,292 / 0,159 và 0,073 / 0,031). Bộ gốc không dấu gần bằng có dấu (0,958 / 0,871); bộ diễn đạt lại không dấu vẫn thấp hơn rõ (0,375 so với 0,679) vì khôi phục dấu kém hơn ở câu ít trùng từ vựng. Khôi phục dấu dựa vào từ vựng của chính kho nên chất lượng phụ thuộc kho đủ lớn; với kho rất nhỏ hoặc chuyên ngành lạ nó kém hơn. Cải thiện có thể: từ điển tiếng Việt chung, hoặc mô hình khôi phục dấu thần kinh (chưa thử).

**Thử mở rộng từ vựng khôi phục dấu bằng danh sách từ chung** (Viet74K, ~74 nghìn mục từ, giấy phép không kiểm được nên không đưa vào repo; [`lab17.py`, `lab17b.py`](../../bench/experiments/README.md)): trộn vào thống kê của kho **làm tệ đi** (độ chính xác từ 0,80 → 0,68 bộ gốc, 0,59 → 0,34 bộ diễn đạt lại; Hit@5 dense 0,885 → 0,823 và 0,490 → 0,375) vì nhiều dạng có dấu hiếm làm mọi từ mơ hồ hơn; chỉ dùng làm dự phòng cho từ không có trong kho thì **không đổi** (0,800 / 0,586; Hit@5 0,865 / 0,500). Kết luận: lỗi còn lại là từ mơ hồ trong ngữ cảnh ("bao" so với "bạo"), không phải từ ngoài từ vựng; không đưa danh sách chung vào. Cải thiện cần mô hình khôi phục dấu theo ngữ cảnh (chưa thử).

**Mở rộng ở 500 nghìn đoạn / 1024 chiều với cấu hình này** (kho tổng hợp; [`scale_pipeline_1024.py`](../../bench/experiments/README.md); chưa tính nhúng câu hỏi ~40 ms): tìm lai p50 `115–126 ms`; thêm/xóa/thay một tài liệu rồi truy vấn đầu tiên `130–170 ms`; dọn vật lý 3 tài liệu `3,6 s`; dựng chỉ mục 500 nghìn đoạn `185 s`.

## Vòng 22 — kích thước đoạn với bộ nhúng `Vietnamese_Embedding`

Mục đích: kết luận "đoạn nhỏ không tốt hơn" của vòng sớm được đo với bộ nhúng sai; đo lại. Cấu hình mặc định của pipeline (lai + RRF, không xếp hạng lại, khôi phục dấu bật), 2 tài liệu luật, chia đoạn cửa sổ từ trượt (`size/overlap`), 96 câu gốc + 96 câu diễn đạt lại (do model soạn, chưa phải `dev`). Vì kích thước đoạn đổi nên `gold_spans` không còn nằm trọn trong một đoạn; ở đây một đoạn trả về được tính **trúng** nếu chứa trọn đoạn vàng, hoặc chứa nửa đầu hoặc nửa sau của nó (cùng thước đo cho mọi kích thước; số ở 512 vì vậy hơi khác vòng 16: 0,958/0,880 và 0,833/0,698 so với 0,958/0,871 và 0,802/0,679). Script ngoài repo (`chunk_size.py`).

| size/overlap (từ) | đoạn | gốc Hit@5 / MRR@5 | diễn đạt lại Hit@5 / MRR@5 |
|---|---|---|---|
| 256/32 | 442 | 0,969 / 0,857 | 0,823 / 0,664 |
| 384/48 | 304 | 0,979 / 0,904 | 0,823 / 0,665 |
| **512/64 (mặc định)** | 223 | 0,958 / 0,880 | 0,833 / 0,698 |
| 768/96 | 136 | 0,969 / 0,878 | 0,844 / 0,656 |
| 1024/128 | 98 | 0,948 / 0,834 | 0,854 / 0,672 |

- Mọi chênh lệch Hit@5 nằm trong ±0,03 (≤ 3 câu trên 96) và MRR@5 trong ±0,05: không phân biệt được với nhiễu của 96 câu (khoảng tin cậy bootstrap của một MRR ở cỡ này ~±0,06 theo vòng trước). Đoạn nhỏ hơn hơi tốt hơn ở bộ gốc (384: MRR 0,904) và kém hơn ở bộ diễn đạt lại; đoạn lớn hơn ngược lại. Không có hướng nhất quán.
- Kết luận: giữ 512/64. Đoạn nhỏ hơn làm số đoạn tăng (256: ×2) tức tăng chi phí bộ nhớ/tìm kiếm mà không có lợi chất lượng đo được; đoạn lớn hơn giảm chi phí nhưng làm câu trả lời sinh ra phải đọc ngữ cảnh dài hơn (chưa đo). Chọn lại khi có `dev` set thật.

## Vòng 23 — xếp hạng lại bằng mô hình mạnh hơn (`BAAI/bge-reranker-v2-m3`)

Mô hình cross-encoder `BAAI/bge-reranker-v2-m3` (Apache-2.0 theo model card, ~568 triệu tham số, bf16, CPU), đứng sau lai + RRF của pipeline mặc định (đoạn 512/64, `Vietnamese_Embedding`), cùng 96 + 96 câu như vòng 22, đo độ trễ truy xuất đầy đủ (4 vCPU dùng chung, một luồng gọi). Khoảng tin cậy là bootstrap ghép cặp 5000 lần trên hiệu MRR từng câu so với không xếp hạng lại (script ngoài repo `rerank_big*.py`).

| Cấu hình | gốc Hit@5 / MRR@5 | diễn đạt lại Hit@5 / MRR@5 | độ trễ mỗi truy vấn |
|---|---|---|---|
| không xếp hạng lại (mặc định) | 0,958 / 0,880 | 0,833 / 0,698 | 50–64 ms |
| `rerank_n=6`, bỏ qua khi hai nhánh đồng ý | 0,958 / 0,899 | 0,854 / 0,752 | 0,5–1,2 s |
| `rerank_n=6`, luôn xếp hạng lại | 0,958 / 0,905 | 0,854 / 0,740 | 1,15 s |
| `rerank_n=10`, luôn, `rank_prior_weight=2` | 0,979 / 0,928 | 0,885 / 0,761 | 1,9–2,0 s |
| `rerank_n=10`, luôn, `rank_prior_weight=0,5` | 0,979 / 0,927 | 0,896 / 0,753 | 1,9–2,0 s |

dMRR so với không xếp hạng lại: `n=6` bỏ qua-khi-đồng-ý **+0,020 [+0,002; +0,041]** (gốc) và **+0,054 [+0,013; +0,095]** (diễn đạt lại); `n=10` luôn **+0,048 [+0,017; +0,085]** và +0,063 [−0,004; +0,132].

- Khác với `mmarco-mMiniLMv2` (vòng 16: không lợi ích), mô hình lớn cho **lợi ích có ý nghĩa thống kê** ở cấu hình `n=6` trên cả hai bộ (khoảng tin cậy loại trừ 0), lớn nhất ở bộ diễn đạt lại (+0,05 MRR, +0,02 Hit@5).
- Giá: 10–20 lần độ trễ truy xuất (0,5–2 s trên 4 vCPU). Mốc A của dự án p95 `< 0,5 s` cho truy xuất chỉ giữ được khi không xếp hạng lại, hoặc trên máy có nhiều lõi hơn/tăng tốc phần cứng. Vì vậy **không bật mặc định**: là tùy chọn chất lượng (`DOCU_RERANK=1 DOCU_RERANK_MODEL=BAAI/bge-reranker-v2-m3`, cùng `DOCU_RERANK_N`, `DOCU_RERANK_ALWAYS=1`, `DOCU_RERANK_PRIOR`). Khuyến nghị thử `n=6` bỏ qua-khi-đồng-ý trước (rẻ nhất, vẫn có ý nghĩa).
- Hạn chế: bộ câu hỏi do model soạn, cấu hình chọn trên chính bộ này (thiên lệch chọn lọc chưa kiểm chéo ở vòng này); xếp hạng lại tăng thêm ~2,3 GB RAM và tranh luồng suy luận với nhúng truy vấn nên thông lượng giảm tương ứng; chưa đo mô hình nhỏ hơn đã chưng cất hay lượng tử hóa int8 cho `bge-reranker-v2-m3`. Giấy phép đã kiểm trên model card, chưa ghi vào STATUS (Q10).

### Vòng 23b — giảm độ trễ của `bge-reranker-v2-m3` (kết quả âm)

Cấu hình `rerank_n=6`, bỏ qua khi hai nhánh đồng ý; cùng 96 + 96 câu; so với bf16, `max_length=512` (cấu hình vòng 23). `int8` = `torch.quantization.quantize_dynamic` các lớp `Linear` tại chỗ (fp32 → qint8; bản gán lại `model` làm hỏng bộ bọc của `sentence-transformers`, nên phải dùng `inplace=True`).

| Biến thể | gốc MRR@5 | diễn đạt lại MRR@5 | độ trễ (gốc / diễn đạt lại) | dMRR so với bf16-512 (gốc; diễn đạt lại) |
|---|---|---|---|---|
| không xếp hạng lại | 0,880 | 0,698 | 60 / 55 ms | — |
| bf16, 512 token | 0,899 | 0,752 | 499 / 927 ms | — |
| bf16, 256 token | 0,859 | 0,726 | 244 / 435 ms | −0,040 [−0,070; −0,014]; −0,026 [−0,057; +0,005] |
| int8, 512 token | 0,899 | 0,762 | 1118 / 2167 ms | +0,000; +0,010 [−0,010; +0,031] |
| int8, 256 token | 0,863 | 0,724 | 449 / 820 ms | −0,037 [−0,068; −0,009]; −0,027 [−0,062; +0,003] |

- `int8` **chậm hơn ~2,2 lần** bf16 mà chất lượng không đổi: trên CPU có AMX, bf16 nhanh hơn `qint8` động. Không dùng.
- Cắt còn 256 token giảm một nửa độ trễ nhưng **mất hết lợi ích** (gốc −0,040, khoảng tin cậy loại trừ 0; MRR 0,859 thấp hơn cả không xếp hạng lại 0,880): nhiều đoạn dài 512 từ bị cắt mất phần chứa đáp án.
- Kết luận: giữ bf16 + 512 token; độ trễ 0,5–1 s trên 4 vCPU là giá của lợi ích đo được. Hướng còn lại (chưa làm): xếp hạng lại trên đoạn con (cửa sổ quanh câu khớp nhất), ONNX/OpenVINO, hoặc máy nhiều lõi.

## Vòng 24 — xếp hạng lại theo cửa sổ tốt nhất của đoạn (`WindowedReranker`)

Ý tưởng: chi phí cross-encoder tăng theo độ dài đầu vào, mà phần lớn đoạn 512 từ không liên quan tới câu hỏi. Với mỗi đoạn trong danh sách rút gọn, chọn cửa sổ (`words` từ, bước `words/2`) có nhiều thuật ngữ truy vấn trùng nhất (token hóa `tokenize_vi`) và chỉ chấm cửa sổ đó. Cùng thiết lập vòng 23 (`bge-reranker-v2-m3` bf16, `rerank_n=6`, bỏ qua khi đồng ý, 96 + 96 câu); dMRR là so với chấm cả đoạn (`full-512`), bootstrap ghép cặp 5000 lần.

| Cấu hình | gốc MRR@5 | diễn đạt lại MRR@5 | độ trễ (gốc / diễn đạt lại) | dMRR so với `full-512` (gốc; diễn đạt lại) |
|---|---|---|---|---|
| không xếp hạng lại | 0,880 | 0,698 | 58 / 48 ms | — |
| `full-512` (cả đoạn) | 0,899 | 0,752 | 543 / 1023 ms | — |
| cửa sổ 120 từ, `max_length` 384 | 0,915 | 0,728 | 213 / 342 ms | +0,016 [−0,005; +0,040]; −0,023 [−0,060; +0,010] |
| cửa sổ 200 từ, `max_length` 384 | 0,918 | 0,736 | 249 / 439 ms | +0,019 [−0,003; +0,045]; −0,015 [−0,045; +0,013] |
| cửa sổ 160 từ, `max_length` 512 | 0,913 | 0,744 | 232 / 414 ms | +0,014 [−0,007; +0,038]; −0,008 [−0,040; +0,023] |

- Mọi khoảng tin cậy so với `full-512` chứa 0: chất lượng **không phân biệt được** với chấm cả đoạn (điểm ước lượng cao hơn ở bộ gốc, thấp hơn một chút ở bộ diễn đạt lại), trong khi độ trễ giảm **2,3–2,5 lần** (0,21–0,25 s và 0,34–0,44 s mỗi truy vấn trên 4 vCPU). So với không xếp hạng lại, ước lượng điểm là +0,03…+0,04 MRR ở cả hai bộ (khoảng tin cậy riêng so với "không xếp hạng lại" chưa tính cho các cửa sổ).
- Khác cắt cứng 256 token (vòng 23b, mất lợi ích): ở đây cửa sổ được **chọn** theo truy vấn nên giữ phần chứa đáp án.
- Cài đặt: `docu.models.WindowedReranker`; bật bằng `DOCU_RERANK=1 DOCU_RERANK_MODEL=BAAI/bge-reranker-v2-m3 DOCU_RERANK_WINDOW=160` (mặc định tắt, 0 = chấm cả đoạn). Cấu hình khuyến nghị khi cần chất lượng: cửa sổ 160, `DOCU_RERANK_N=6`.
- Hạn chế: bộ câu hỏi do model soạn, cấu hình chọn trên chính bộ này (chưa kiểm chéo thiên lệch chọn lọc); cửa sổ được chọn theo trùng từ nên có thể bỏ lỡ đáp án diễn đạt khác hẳn (dấu hiệu: bộ diễn đạt lại thấp hơn bộ gốc); độ trễ 0,2–0,4 s vẫn cộng thêm vào mốc A.

### Vòng 24b — kiểm trên câu gõ không dấu và sửa lỗi truy vấn của bộ xếp hạng lại

Để kiểm bớt thiên lệch chọn lọc (cấu hình vòng 23–24 chọn trên bộ gốc/diễn đạt lại), đo trên hai bộ **gõ không dấu** (cùng câu hỏi bỏ dấu; phong cách đầu vào khác, nhưng không phải câu hỏi độc lập) với `bge-reranker-v2-m3` bf16, `rerank_n=6`.

**Lỗi tìm thấy:** `Retriever` đưa cho cross-encoder câu hỏi **gốc không dấu**, trong khi nhánh vector dùng câu đã khôi phục dấu; cross-encoder so câu không dấu với đoạn có dấu nên không có ích (và chọn cửa sổ theo từ trùng cũng lệch). Sửa: dùng câu đã khôi phục dấu (`dense_query`) cho cả xếp hạng lại (`pipeline.py`, có test `test_reranker_receives_the_accent_restored_query`).

| Cấu hình | gõ không dấu MRR@5 | diễn đạt lại không dấu MRR@5 | dMRR so với không xếp hạng lại |
|---|---|---|---|
| không xếp hạng lại | 0,808 | 0,386 | — |
| cả đoạn, **trước sửa** | 0,800 | 0,347 | −0,008 [−0,039; +0,023]; −0,039 [−0,081; +0,002] |
| cửa sổ 160, **trước sửa** | 0,837 | 0,398 | +0,029 [−0,008; +0,067]; +0,012 [−0,033; +0,060] |
| cả đoạn, sau sửa | 0,865 | 0,422 | **+0,057 [+0,024; +0,094]**; +0,036 [−0,007; +0,081] |
| cửa sổ 160, sau sửa | 0,863 | 0,449 | **+0,055 [+0,024; +0,088]**; **+0,062 [+0,023; +0,105]** |

- Sau sửa, xếp hạng lại có lợi ích có ý nghĩa thống kê cả ở câu gõ không dấu (+0,055…+0,062 MRR cho cửa sổ 160); cửa sổ 160 ngang cả đoạn nhưng nhanh hơn ~2,4 lần (259 / 458 ms so với 558 / 1098 ms). Đây là bằng chứng độc lập một phần với lựa chọn cấu hình ở vòng 24, vì câu hỏi gốc vẫn là cùng bộ.
- Khuyến nghị cập nhật: nếu bật xếp hạng lại thì dùng cửa sổ 160 (`DOCU_RERANK_WINDOW=160`).

### Vòng 24d — định tuyến xếp hạng lại theo truy vấn (kết quả âm)

Mục tiêu: giữ lợi ích của xếp hạng lại (cửa sổ 160, `bge-reranker-v2-m3`) mà chỉ xếp hạng lại một phần truy vấn. Mô phỏng ngoại tuyến trên cả bốn bộ (gốc, diễn đạt lại, và hai bộ không dấu; 384 câu), mỗi câu có sẵn kết quả "không xếp hạng lại" và "luôn xếp hạng lại". Tín hiệu: hai nhánh đồng ý ở hạng 1 (`agree`); độ chênh cosin giữa hai vector gần nhất (`margin`); hạng 1 của vector có nằm trong top-5 BM25 không.

| Chính sách | tỉ lệ xếp hạng lại | MRR@5 gộp | gốc | diễn đạt lại | không dấu | diễn đạt lại không dấu |
|---|---|---|---|---|---|---|
| không bao giờ | 0 | 0,693 | 0,880 | 0,698 | 0,808 | 0,386 |
| luôn luôn | 1,00 | 0,743 | 0,913 | 0,742 | 0,863 | 0,454 |
| **bỏ qua khi `agree` (mặc định)** | **0,65** | **0,742** | 0,913 | 0,744 | 0,863 | 0,449 |
| `margin < 0,01` | 0,21 | 0,720 | 0,900 | 0,738 | 0,828 | 0,415 |
| `margin < 0,02` | 0,41 | 0,725 | 0,905 | 0,727 | 0,839 | 0,428 |
| `margin < 0,04` | 0,66 | 0,740 | 0,912 | 0,739 | 0,858 | 0,452 |
| hạng 1 vector không nằm trong top-5 BM25 | 0,44 | 0,726 | 0,888 | 0,739 | 0,831 | 0,445 |

- Chính sách mặc định (bỏ qua khi hai nhánh đồng ý) đã gần tối ưu: giữ 99% lợi ích (0,742 so với 0,743) cho 65% truy vấn. Tín hiệu chênh cosin không tốt hơn ở cùng tỉ lệ (0,740 ở 0,66) và các ngưỡng rẻ hơn mất lợi ích tỉ lệ thuận (0,725 ở 0,41). Không có tín hiệu rẻ nào tách được nhóm "xếp hạng lại không giúp" tốt hơn việc hai nhánh đồng ý.
- Kết luận: giữ nguyên chính sách hiện tại; muốn giảm chi phí xếp hạng lại phải giảm đầu vào (cửa sổ) hoặc giảm `rerank_n`, không phải bỏ thêm truy vấn.

### Vòng 24e — số ứng viên xếp hạng lại (`rerank_n`)

Cửa sổ 160, `bge-reranker-v2-m3`, bỏ qua khi đồng ý, 384 câu (4 bộ), độ trễ truy xuất đầy đủ trung bình mỗi câu trên 4 vCPU dùng chung, dMRR so với `rerank_n=6` (bootstrap ghép cặp).

| `rerank_n` | MRR@5 gộp | gốc | diễn đạt lại | không dấu | diễn đạt lại không dấu | ms/câu | dMRR so với 6 |
|---|---|---|---|---|---|---|---|
| 0 (không xếp hạng lại) | 0,693 | 0,880 | 0,698 | 0,808 | 0,386 | 52 | — |
| 2 | 0,693 | 0,880 | 0,698 | 0,808 | 0,386 | 158 | −0,049 [−0,069; −0,030] |
| 3 | 0,712 | 0,881 | 0,714 | 0,838 | 0,416 | 211 | −0,030 [−0,044; −0,017] |
| 4 | 0,723 | 0,900 | 0,720 | 0,852 | 0,420 | 237 | −0,019 [−0,031; −0,009] |
| **6 (mặc định)** | **0,742** | 0,913 | 0,744 | 0,863 | 0,449 | 323 | — |
| 8 | 0,751 | 0,915 | 0,760 | 0,877 | 0,453 | 423 | +0,009 [−0,001; +0,020] |

- Lợi ích tăng đều theo `rerank_n` tới 6; từ 6 lên 8 thêm +0,009 (khoảng tin cậy chứa 0) trong khi chi phí tăng tuyến tính. Với `rerank_n ≤ 2` xếp hạng lại **không đổi được thứ tự nào** (độ lệch hạng `rank_prior_weight=4` áp đảo) nhưng vẫn tốn thời gian: không dùng.
- Mỗi ứng viên bỏ đi mất ~0,015–0,03 MRR để đổi ~25–50 ms: `rerank_n=6` là điểm gập hợp lý; giữ làm mặc định khuyến nghị.

### Vòng 24f — trọng số độ lệch hạng (`rank_prior_weight`) với cửa sổ 160

Cửa sổ 160, `rerank_n=6`, bỏ qua khi đồng ý, 384 câu (4 bộ); `rank_prior_weight` là trọng số trừ độ lệch hạng khỏi điểm z của cross-encoder (`combine_scores`); dMRR so với mặc định 4.

| `rank_prior_weight` | MRR@5 gộp | gốc | diễn đạt lại | không dấu | diễn đạt lại không dấu | dMRR so với 4 |
|---|---|---|---|---|---|---|
| 0,5 | 0,745 | 0,917 | 0,739 | 0,899 | 0,426 | +0,003 [−0,014; +0,020] |
| 1 | 0,748 | 0,915 | 0,743 | 0,901 | 0,432 | +0,005 [−0,012; +0,022] |
| 2 | 0,746 | 0,915 | 0,747 | 0,889 | 0,432 | +0,004 [−0,010; +0,018] |
| **4 (mặc định)** | 0,742 | 0,913 | 0,744 | 0,863 | 0,449 | — |
| 8 | 0,728 | 0,900 | 0,738 | 0,845 | 0,428 | −0,014 [−0,027; −0,003] |
| 16 | 0,693 | 0,880 | 0,698 | 0,808 | 0,386 | −0,049 [−0,068; −0,030] |

- Từ 0,5 đến 4 phẳng: chênh lệch ≤ 0,005 MRR, khoảng tin cậy chứa 0; từ 8 trở lên xấu đi có ý nghĩa (16 triệt tiêu hoàn toàn xếp hạng lại). Không có lý do đổi mặc định 4 (hoặc 2): giữ nguyên, tránh quá khớp 384 câu của chính bộ này. Bộ không dấu nghiêng về trọng số thấp, bộ diễn đạt lại không dấu nghiêng về 4: tín hiệu trái chiều nên càng không nên tinh chỉnh thêm.

## Vòng 28 — khôi phục dấu: trọng số tần suất từ (`unigram_weight`)

Câu hỏi gõ không dấu là phần kém nhất của pipeline (MRR@5 0,808 và 0,386 trên hai bộ không dấu, so với 0,880 và 0,698 khi có dấu). Bộ khôi phục dấu (`docu.accents`, Viterbi unigram + bigram) trước đây dùng `unigram_weight = 0,3`, `bigram_alpha = 0,1`.

**Số đo nội tại** (không qua truy xuất, nên không nhiễu bởi nhúng): bỏ dấu 192 câu hỏi (gốc + diễn đạt lại), khôi phục từ thống kê của chính hai văn bản luật, so với câu gốc theo từ (script ngoài repo `accent_acc*.py`):

| `unigram_weight` (`alpha = 0,1`) | độ chính xác theo từ |
|---|---|
| 0,0 | 0,626 |
| **0,3 (cũ)** | **0,693** |
| 0,6 | 0,746 |
| 1,0 | 0,788 |
| **1,5** | **0,830** |
| 2,0 | 0,824 |
| 3,0 | 0,810 |
| 6,0 | 0,777 |

Trọng số bigram lớn (quá khớp thống kê bigram thưa của kho nhỏ) làm hỏng; cực đại phẳng quanh 1,5–2,0. Tìm kiếm chùm (beam) 1/3/8 hay trung bình vector của n-best (n = 2, 3, 5) **không** tốt hơn đặt lại trọng số (n-best làm giảm MRR bộ diễn đạt lại không dấu, −0,04…−0,06).

**Truy xuất** (pipeline mặc định, không xếp hạng lại, 96 + 96 câu không dấu, dMRR so với cũ, bootstrap ghép cặp):

| `unigram_weight` | không dấu MRR@5 | diễn đạt lại không dấu MRR@5 | dMRR so với 0,3 |
|---|---|---|---|
| 0,3 (cũ) | 0,808 | 0,386 | — |
| 1,0 | 0,833 | 0,481 | +0,025 [−0,023; +0,073]; +0,095 [+0,031; +0,164] |
| **1,5 (mới mặc định)** | 0,854 | 0,512 | **+0,046 [−0,004; +0,096]; +0,126 [+0,055; +0,197]** |
| 2,0 | 0,855 | 0,513 | +0,047 [−0,002; +0,097]; +0,127 [+0,058; +0,198] |
| 3,0 | 0,826 | 0,497 | +0,018 [−0,030; +0,068]; +0,111 [+0,035; +0,186] |

- Chọn `unigram_weight = 1,5` làm mặc định (cực đại của số đo nội tại, giữa vùng phẳng của truy xuất); cải thiện có ý nghĩa thống kê ở bộ diễn đạt lại không dấu (+0,126 MRR) và gần có ý nghĩa ở bộ không dấu gốc (+0,046). Hai tín hiệu độc lập (độ chính xác theo từ và truy xuất) cùng chiều. Câu có dấu không đổi (bộ khôi phục chỉ áp dụng cho câu không dấu).
- **Kiểm tổng quát hóa (huấn luyện thống kê trên văn bản này, thử trên câu hỏi của văn bản kia, từ vựng ít trùng):** độ chính xác theo từ ở `unigram_weight` 0,3 / 1,0 / **1,5** / 2,0 / 3,0 là 0,615 / 0,712 / **0,780** / 0,774 / 0,768 (huấn luyện trên Luật lao động, thử trên Luật BHXH) và 0,634 / 0,702 / **0,752** / 0,749 / 0,736 (ngược lại). Cực đại vẫn ở 1,5 và mức tăng so với 0,3 còn lớn hơn khi kho không chứa câu hỏi (+0,12…+0,17): lựa chọn không phải do quá khớp từ vựng trong kho.
- Hạn chế: thống kê từ hai văn bản luật (kho nhỏ, từ vựng gần với câu hỏi); kho lớn có bigram dày hơn có thể ưa trọng số thấp hơn một chút: `AccentRestorer(unigram_weight=..., bigram_alpha=...)` cấu hình được. Bộ câu hỏi do model soạn, không phải `dev`.

## Vòng 29 — thêm tài liệu nhiễu: chất lượng khi kho lớn hơn

Thêm vào kho tài liệu thứ ba **không liên quan tới câu hỏi**: Công báo số 1105–1106 (96 trang, chứa Luật `76/2025/QH15` sửa đổi Luật Doanh nghiệp và các văn bản khác; [nguồn](https://congbaocdn.chinhphu.vn/CongBaoCP/CongBao/2025/8/45864/58268-1-1105-1106.pdf), SHA-256 trong [CORPUS-MANIFEST](../../eval/CORPUS-MANIFEST.md)), Docling như hai văn bản kia, đoạn 512/64. Kho tăng 223 → 351 đoạn (+57%). Pipeline mặc định (không xếp hạng lại, `unigram_weight = 1,5`), cùng bốn bộ câu hỏi (96 câu mỗi bộ), Hit@5 / MRR@5:

| Bộ | 2 văn bản (223 đoạn) | 3 văn bản (351 đoạn) | dMRR |
|---|---|---|---|
| gốc | 0,958 / 0,880 | 0,958 / 0,879 | −0,001 |
| diễn đạt lại | 0,833 / 0,698 | 0,833 / 0,680 | −0,018 |
| không dấu | 0,948 / 0,854 | 0,948 / 0,841 | −0,013 |
| diễn đạt lại không dấu | 0,708 / 0,512 | 0,698 / 0,483 | −0,029 |

- Thêm 57% đoạn nhiễu làm MRR@5 giảm ≤ 0,03 (đa số ≤ 0,02) và không đổi Hit@5 ở bộ gốc: truy xuất giữ chất lượng khi kho lớn hơn và có chủ đề lạ; suy giảm tập trung ở các bộ khó (diễn đạt lại, không dấu), đúng với mong đợi vì từ vựng pháp lý chung (điều, khoản, người lao động…) trùng giữa các luật.
- Hạn chế: chỉ một tài liệu nhiễu và các câu hỏi cho hai văn bản gốc; chưa có câu hỏi cho tài liệu mới nên chưa đo trường hợp câu hỏi thuộc tài liệu nhiễu. Không vào Ledger.

## Kết luận

Đạt cả ba mục tiêu trên bộ `smoke` ở máy này: xếp hạng lại p95 `161 ms` (≤ 250 ms), tổng mốc A p95 `267 ms` (< 500 ms), Hit@5/MRR@5 `0,885/0,781` so với `0,875/0,706` khi không xếp hạng lại.

Hạn chế khi diễn giải:
1. **Cải thiện Hit@5 chỉ là 1 câu** (84 → 85 trên 96); không có khoảng tin cậy. Cải thiện MRR@5 (+0,075) rõ hơn nhưng cũng chưa kiểm bootstrap ghép cặp. Không kết luận "tốt hơn" cho tới khi kiểm trên `dev` thật.
2. Cấu hình chọn theo bộ `smoke` do model soạn; có thể quá khớp với bộ này.
3. Số đo trên VM 4 vCPU dùng chung, nhiễu lớn; p95 từ 96 mẫu (2 lần đo mỗi câu, lấy nhanh nhất).
4. Đổi bộ nhúng từ `qwen3-embedding:0.6b` (Ollama, lượng tử hóa GGUF) sang bản bf16 trong tiến trình làm thay đổi cả baseline; so sánh chặt với docs-qa phải nêu rõ.
5. Giấy phép: `mmarco-mMiniLMv2` và `Qwen3-Embedding-0.6B` cần xác nhận trên model card trước khi dùng thương mại (Q10); chưa kiểm.
6. Chưa thử: ONNX/OpenVINO, bf16+int8 kết hợp, trộn trọng số RRF, viết lại câu hỏi, sinh câu hỏi lúc nạp (ADR-006), mô hình nhúng khác, máy nhiều nhân hơn.
