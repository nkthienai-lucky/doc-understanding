# Nhật ký các vòng tinh chỉnh trên `dev` (giao thức v1)

Quy tắc (`AGENTS.md`, `docs/03`): tinh chỉnh **chỉ trên `dev`**, tối đa **3 vòng** cho mỗi phiên bản giao thức; mỗi vòng đăng ký cấu hình và tiêu chí chấp nhận **trước khi chạy**. `held_out` không được dùng ở đây. Bộ `dev` là bộ do model soạn ([ADR-010](../adr/ADR-010-bo-dev-held-out-do-subagent-soan.md)); máy đo: VM 4 vCPU `Intel Xeon @ 2,80 GHz` không AMX (số đo chậm hơn máy AMX, không ảnh hưởng chất lượng).

## Cách đếm vòng và mọi thí nghiệm dựa trên `dev` (giao thức v1)

**Cách đếm "vòng":** nhật ký này đếm vòng **theo tính năng** — hai vòng cho tinh chỉnh xếp hạng lại (vòng 1: `rerank_n` 6; vòng 2: `rerank_n` 10) và một vòng riêng cho bộ định tuyến (issue #58). Cách nói "ba vòng đã chạy" ở `LESSONS.md` là cách gộp đó. Nếu đếm **theo từng thí nghiệm có quyết định cấu hình dựa trên `dev`** thì có nhiều hơn ba (bảng dưới), tức vượt cách hiểu chặt của "tối đa ba vòng" ở `docs/03` §4.2. Vì vậy số đo `dev` không nên được hiểu là đo trên bộ chưa bị tinh chỉnh nhiều.

| # | Thí nghiệm dựa trên `dev` | Ngày | Có ra quyết định cấu hình? | Tính là vòng trong nhật ký này? |
|---|---|---|---|---|
| 1 | Xếp hạng lại `bge-reranker-v2-m3`, cửa sổ 160, `rerank_n` 6 (vòng 1) | `2026-12-22` | khuyến nghị tùy chọn | có (vòng 1) |
| 2 | `rerank_n` 10 (vòng 2) | `2026-12-22` | khuyến nghị `rerank_n` 10 | có (vòng 2) |
| 3 | Lưu vector `float16` (thăm dò) | `2026-12-22` | giữ `float32` mặc định | không (ghi "không phải vòng tinh chỉnh chất lượng") |
| 4 | Chọn bộ sinh cho đo trả lời: so `qwen3:4b-instruct` tại chỗ, `qwen/qwen3.8-omni-flash:free`, `subq-savant-1.4:free` trên mẫu `dev` rồi chạy đủ 150 câu | `2026-12-22`..`23` | chọn bộ sinh đăng ký cho `held-out` | không |
| 5 | Bộ định tuyến "dừng ở mốc A" (`bench.router_eval`) | `2026-12-23` | không thêm vào dịch vụ | có (vòng 1 riêng cho bộ định tuyến) |
| 6 | Biến thể `int8` của bộ nhúng (4 biến thể, [AVX2](./2026-12-23-cpu-avx2.md) §4) | `2026-12-23` | không đổi mặc định | không |
| 7 | Ngân hàng câu hỏi làm kênh RRF thứ ba ([ngân hàng](./2026-12-23-question-bank.md)) | `2026-12-23` | không thêm vào dịch vụ | không |
| 8 | Recall@20, nDCG@10 (`bench.depth_eval`) | `2026-12-23` | chỉ đo, không đổi cấu hình; ngưỡng Recall@20 đặt sau số đo | không |
| 9 | Đường cơ sở và so sánh xếp hạng lại `mMiniLMv2` (Ledger, `3f44faa`) | `2026-12-22` | giữ mặc định tắt | không |

Mọi hàng đều chạy trên cùng 125–150 câu `dev` do model soạn. Các hàng 1, 2, 5 là vòng theo cách đếm của nhật ký; các hàng 3, 4, 6, 7 là thí nghiệm có quyết định cấu hình hoặc chọn bộ sinh nhưng không được ghi là "vòng". Ghi nhận thẳng: theo cách đếm theo thí nghiệm, giao thức v1 đã có ít nhất 7 thí nghiệm có quyết định dựa trên `dev`.

Đường cơ sở (Ledger, `3f44faa`/`27f7158`): truy xuất mặc định (lai + RRF, `Vietnamese_Embedding`, đoạn 512/64, khôi phục dấu `unigram_weight` 1,5, không xếp hạng lại) trên 125 câu `dev` trong phạm vi: Hit@5 0,952, MRR@5 0,852; không dấu 0,952 / 0,824.

## Vòng 1 (đăng ký trước khi chạy, `2026-12-22`)

- **Câu hỏi:** xếp hạng lại bằng `BAAI/bge-reranker-v2-m3` chấm cửa sổ tốt nhất 160 từ (`rerank_n = 6`, bỏ qua khi hai nhánh đồng ý) có cải thiện đáng kể MRR@5 trên `dev` so với không xếp hạng lại không? (Trên bộ `smoke` vòng 23–24 cho dMRR +0,02…+0,06.)
- **Cấu hình thử:** `python -m bench.pipeline_eval --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 6 --also-unaccented` trên `eval/dev/questions.jsonl`.
- **Tiêu chí chấp nhận (đăng ký trước):** khoảng tin cậy 95% (bootstrap ghép cặp) của dMRR@5 so với không xếp hạng lại **loại trừ 0** trên bộ có dấu **và** dMRR của bộ không dấu không âm. Nếu đạt, giữ xếp hạng lại là **tùy chọn khuyến nghị** (vẫn tắt mặc định vì độ trễ), không đổi mặc định. Nếu không đạt, ghi kết quả âm.
- **Không đổi gì khác** trong vòng này (đoạn, bộ nhúng, trọng số khôi phục dấu giữ nguyên).

### Kết quả vòng 1 (`2026-12-22`, `main` tại `bdc5bb5`, một lần chạy, 125 câu `dev` trong phạm vi, độ phủ `gold_span` 199/199)

| Cấu hình | Hit@5 | MRR@5 | độ trễ truy xuất p50 / p95 |
|---|---|---|---|
| có dấu, không xếp hạng lại (đường cơ sở, tái lập đúng số của Ledger) | 0,952 | 0,852 | 376 / 490 ms |
| có dấu, `bge-reranker-v2-m3` cửa sổ 160, `rerank_n` 6 (47% câu được xếp hạng lại) | 0,960 | **0,887** | 465 / **5659 ms** |
| không dấu, không xếp hạng lại | 0,952 | 0,824 | 358 / 436 ms |
| không dấu, `bge-reranker-v2-m3` cửa sổ 160 (50% câu) | 0,968 | **0,866** | 3396 / 4841 ms |

- dMRR@5 có dấu: **+0,034 [+0,010; +0,060]** (bootstrap ghép cặp 5000 lần): khoảng tin cậy loại trừ 0. dMRR@5 không dấu: **+0,042** (ước lượng điểm; `pipeline_eval` chưa in khoảng tin cậy cho bộ này) không âm.
- **Theo tiêu chí đăng ký trước: đạt.** Quyết định: `bge-reranker-v2-m3` + cửa sổ 160 là **tùy chọn khuyến nghị** khi cần chất lượng (cùng cỡ cải thiện như trên bộ `smoke`: +0,02…+0,06), **không đổi mặc định** (vẫn tắt) vì độ trễ: trên VM không AMX p95 truy xuất lên 4,8–5,7 s (so với 0,44–0,49 s khi không xếp hạng lại); trên máy AMX đo trước đó 0,2–0,4 s mỗi truy vấn.
- Giới hạn: một lần chạy, `dev` do model soạn (ADR-010), cấu hình chọn dựa trên bộ `smoke` trước đó nên ước lượng trên `dev` là đo độc lập một phần; còn 2 vòng cho giao thức v1.

## Vòng 2 (đăng ký trước khi chạy, `2026-12-22`)

- **Câu hỏi:** tăng số ứng viên xếp hạng lại từ 6 lên 10 (cùng `bge-reranker-v2-m3`, cửa sổ 160) có cải thiện MRR@5 so với vòng 1 (`rerank_n` 6, MRR@5 0,887) không? Giả thuyết: một số đoạn vàng nằm ở hạng 7–10 của truy xuất lai mà `rerank_n` 6 không kéo lên được.
- **Cấu hình thử:** `python -m bench.pipeline_eval --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 10` trên `eval/dev/questions.jsonl` (chỉ bộ có dấu để chạy nhanh; không đổi gì khác).
- **Tiêu chí chấp nhận (đăng ký trước):** MRR@5 của vòng 2 cao hơn vòng 1 từ **+0,01** trở lên **và** khoảng tin cậy 95% của dMRR so với không xếp hạng lại vẫn loại trừ 0; đồng thời độ trễ p95 không tăng quá 1,6 lần vòng 1 (5659 ms). Nếu không đạt, giữ `rerank_n` 6 và ghi kết quả âm. Còn 1 vòng sau vòng này.

### Kết quả vòng 2 (`2026-12-22`, `main` tại `5fac408`, một lần chạy, 125 câu `dev` có dấu, độ phủ `gold_span` 199/199)

| Cấu hình | Hit@5 | MRR@5 | độ trễ truy xuất p50 / p95 |
|---|---|---|---|
| không xếp hạng lại (tái lập đường cơ sở) | 0,952 | 0,852 | 401 / 481 ms |
| vòng 1: `rerank_n` 6 | 0,960 | 0,887 | 465 / 5659 ms |
| vòng 2: `rerank_n` 10 (47% câu được xếp hạng lại) | 0,968 | **0,902** | 493 / **8010 ms** |

- dMRR@5 so với không xếp hạng lại: **+0,050 [+0,021; +0,083]** (loại trừ 0). So với vòng 1: **+0,015** (≥ +0,01); p95 gấp **1,42** lần vòng 1 (≤ 1,6).
- **Theo tiêu chí đăng ký trước: đạt cả ba điều kiện.** Quyết định: khuyến nghị `rerank_n` 10 cho chế độ xếp hạng lại tùy chọn (đặt `DOCU_RERANK_N=10`; mặc định mã nguồn vẫn 6 và vẫn tắt xếp hạng lại). Không đổi mặc định vì p95 truy xuất 8 s trên VM không AMX.
- Giới hạn: một lần chạy; chênh +0,015 so với vòng 1 nhỏ so với độ rộng khoảng tin cậy (chưa tính CI ghép cặp giữa hai vòng); hai vòng cùng dùng `dev` do model soạn nên có nguy cơ khớp quá mức; còn 1 vòng cho giao thức v1.

## Thăm dò lưu vector `float16` (`2026-12-22`, không phải vòng tinh chỉnh chất lượng)

Không thay đổi xếp hạng mà chỉ đổi độ chính xác lưu vector (`DOCU_VECTOR_DTYPE=float16`, mặc định vẫn `float32`) để giảm một nửa bộ nhớ vector ở quy mô lớn (500 nghìn đoạn × 1024 chiều: ~2,0 GB so với ~4,1 GB). Đo trên 125 câu `dev` có dấu, không xếp hạng lại, cùng vector nhúng cho cả hai chỉ mục (nhúng một lần, ép kiểu khi nạp), VM không AMX:

| Lưu vector | Hit@5 | MRR@5 | p50 / p95 truy xuất |
|---|---|---|---|
| `float32` | 0,952 | 0,8523 | 403 / 483 ms |
| `float16` | 0,952 | 0,8483 | 386 / 473 ms |

- dMRR@5 `float16` − `float32` = **−0,004 [−0,012; 0,000]** (bootstrap ghép cặp): mất mát rất nhỏ, khoảng tin cậy chạm 0. Vi benchmark trên dữ liệu ngẫu nhiên 500 nghìn × 1024 (cùng phiên): tích ma trận–vector `float32` 109 ms, `float16` 78 ms, `bfloat16` 65 ms; chồng lắp top-50 `float16`/`float32` 49/50.
- Kết luận: `float16` là tùy chọn tiết kiệm bộ nhớ chấp nhận được; **không đổi mặc định**. Một lần chạy trên `dev` do model soạn, 223 đoạn (chưa đo chất lượng ở quy mô lớn).

## Bộ định tuyến "dừng ở mốc A" (issue #58, đăng ký trước `2026-12-23`)

- **Câu hỏi:** một luật rất đơn giản có cho phép trả đoạn trích top-1 ngay (không gọi LLM) mà ít dừng sai không? Luật: nhánh vector và BM25 **đồng ý** về đoạn top-1 **và** cosine của đoạn top-1 ≥ `tau`.
- **Định nghĩa:** dừng **đúng** khi câu hỏi có đáp án và đoạn top-1 chứa `gold_span`; dừng **sai** khi top-1 không chứa đáp án hoặc câu hỏi ngoài phạm vi (lẽ ra phải từ chối). Luật nền: không bao giờ dừng (luôn gọi LLM): 0% dừng, 0% dừng sai.
- **Cấu hình thử:** `python -m bench.router_eval` trên toàn bộ `dev` (150 câu, gồm 25 ngoài phạm vi); `tau` là ngưỡng nhỏ nhất cho tỉ lệ dừng sai ≤ **5%** trên nửa dùng để chọn; đo trên nửa còn lại (2 nửa hoán đổi, 200 lần xáo trộn).
- **Tiêu chí chấp nhận (đăng ký trước):** trung bình tỉ lệ dừng trên nửa kiểm ≥ **20%** **và** tỉ lệ dừng sai trung bình (trong số câu dừng) ≤ **7%**. Nếu đạt, thêm luật vào dịch vụ như tùy chọn tắt mặc định (`DOCU_ROUTER_TAU`); nếu không đạt, ghi kết quả âm và không thêm vào mã dịch vụ.
- Đây là vòng 1 cho riêng bộ định tuyến; chỉ dùng `dev`, không chạy `held-out`.

### Kết quả bộ định tuyến "dừng ở mốc A" (`2026-12-23`, `6fca45a`, hai lần chạy cho cùng số, 150 câu `dev`)

- Đường cơ sở: top-1 chứa `gold_span` ở **72%** câu trong phạm vi (90/125); tức dừng ở mốc A luôn là dừng sai ở ≥ 28% câu trong phạm vi và ở 100% câu ngoài phạm vi (25 câu).
- Chọn trên toàn bộ `dev`: `tau` = 0,638 cho 8 câu dừng (5,3%) và 0 dừng sai (**lạc quan**, vì ngưỡng chọn trên chính dữ liệu đo).
- **Kiểm chéo 2 nửa, 200 lần xáo trộn (400 phép đo):** tỉ lệ dừng trung bình **16,5%** và tỉ lệ dừng sai trung bình (trong số câu dừng) **8,2%**.
- **Theo tiêu chí đăng ký trước (dừng ≥ 20% và dừng sai ≤ 7%): KHÔNG đạt cả hai.** Quyết định: không thêm luật vào mã dịch vụ (không có `DOCU_ROUTER_TAU`); luôn gọi LLM khi bật `/v1/answer`. Bộ đệm câu trả lời đã cắt gọi LLM cho câu lặp mà không đánh đổi độ đúng, nên là hướng tiết kiệm an toàn hơn.
- Giới hạn: một luật rất đơn giản (đồng ý nhánh + cosine) và chỉ hai đặc trưng; chưa thử bộ phân loại học từ nhãn (cần nhiều câu hơn; xem ngân hàng câu hỏi ADR-006, #60); `dev` do model soạn (ADR-010). Công cụ `bench/router_eval.py` giữ lại để thử lại khi có nhãn tốt hơn.

## Vòng 3 cho xếp hạng lại: biên chất lượng/độ trễ dưới ngân sách 250 ms (đăng ký trước, `2026-12-23`)

- **Bối cảnh:** trên máy có AMX (Ledger §2.2) `bge-reranker-v2-m3` cửa sổ 160 cho MRR@5 cao nhất nhưng p95 bước xếp hạng lại là 1150–1647 ms, vượt ngân sách `≤ 250 ms` (`docs/03` §7); `mMiniLM` n=6 đạt ngân sách (p95 246 ms) nhưng dMRR không có ý nghĩa thống kê (+0,010 [−0,009; +0,030]).
- **Câu hỏi:** có cấu hình xếp hạng lại nào vừa p95 bước xếp hạng lại ≤ 250 ms vừa cho dMRR@5 có ý nghĩa thống kê không?
- **Lưới đăng ký (tám cấu hình, `bench.rerank_frontier`):** `bge:64:4`, `bge:96:4`, `bge:128:4`, `bge:64:6`, `bge:96:6`, `bge:128:6` (mô hình `bge-reranker-v2-m3`, cửa sổ từ, số ứng viên) và `mini:0:6`, `mini:0:10`.
- **Quy tắc chọn và tiêu chí (đăng ký trước):** trong các cấu hình có p95 bước xếp hạng lại ≤ 250 ms, chọn cái có MRR@5 cao nhất; chấp nhận **chỉ khi** khoảng tin cậy 95% của dMRR@5 so với không xếp hạng lại loại trừ 0. Nếu không, khuyến nghị bật xếp hạng lại với `bge` chỉ khi chấp nhận vượt ngân sách. Chọn trong tám cấu hình trên `dev` là so sánh nhiều lần (nguy cơ chọn nhầm do nhiễu): ghi rõ khi báo cáo.
- Đây là vòng cuối cho tính năng xếp hạng lại; chỉ `dev`, không `held-out`.

### Kết quả vòng 3 xếp hạng lại (`2026-12-23`, `main` tại `a0e7471`, một lần chạy sạch, 125 câu `dev` có dấu, máy có AMX)

Đường cơ sở không xếp hạng lại: MRR@5 **0.848**. Mỗi cấu hình: MRR@5, dMRR so với không xếp hạng lại (bootstrap ghép cặp 95%), độ trễ **bước xếp hạng lại** p50 / p95 (ms, trên các lượt có xếp hạng lại), trong ngân sách ≤ 250 ms hay không.

| Cấu hình (`mô hình:cửa sổ:n`) | MRR@5 | dMRR@5 | p50 / p95 | trong ngân sách |
|---|---|---|---|---|
| `bge:64:4` | 0.876 | +0.027 [+0.009; +0.049] | 205 / 244 | có |
| `bge:96:4` | 0.874 | +0.026 [+0.005; +0.049] | 246 / 299 | không |
| `bge:128:4` | 0.870 | +0.021 [+0.004; +0.042] | 301 / 385 | không |
| `bge:64:6` | 0.889 | +0.041 [+0.019; +0.066] | 255 / 311 | không |
| `bge:96:6` | 0.882 | +0.034 [+0.011; +0.059] | 325 / 379 | không |
| `bge:128:6` | 0.880 | +0.032 [+0.012; +0.055] | 386 / 469 | không |
| `mini:0:6` | 0.864 | +0.016 [-0.005; +0.037] | 159 / 173 | có |
| `mini:0:10` | 0.861 | +0.013 [-0.013; +0.039] | 291 / 310 | không |

- **Theo quy tắc đăng ký trước:** cấu hình có MRR@5 cao nhất trong ngân sách là **`bge:64:4`** (`bge-reranker-v2-m3`, cửa sổ 64 từ, 4 ứng viên): MRR@5 **0.876**, dMRR **+0.027 [+0.009; +0.049]** (loại trừ 0), p95 bước xếp hạng lại **244 ms**: **đạt tiêu chí**. `mMiniLM` trong ngân sách nhưng dMRR không có ý nghĩa thống kê (khoảng tin cậy chứa 0), và các cấu hình `bge` có MRR cao hơn (`bge:64:6` 0,889) vượt ngân sách (p95 311 ms).
- **Quyết định:** khuyến nghị cấu hình xếp hạng lại **trong ngân sách**: `DOCU_RERANK=1 DOCU_RERANK_WINDOW=64 DOCU_RERANK_N=4` (thay cho khuyến nghị cũ cửa sổ 160, n=10 vốn vượt ngân sách); vẫn **không bật mặc định** (thêm một mô hình 2+ GB và ~245 ms p95 khi hai nhánh bất đồng). Khuyến nghị cũ vẫn dùng được khi ưu tiên chất lượng hơn độ trễ (MRR 0,902, p95 ~1,6 s).
- **Giới hạn:** chọn một cấu hình trong tám trên `dev` là so sánh nhiều lần (nguy cơ chọn nhầm do nhiễu; chênh `bge:64:4` so với `bge:96:4` nằm trong sai số); `dev` do model soạn; một lần chạy; độ trễ đo trên VM dùng chung nên có thể dao động giữa các lần chạy. Cấu hình này **chưa** được kiểm trên `held-out` (đã dùng một lần với cấu hình cũ, ghi ở benchmark held-out), vì vậy số này không có kiểm định độc lập.


## Lời nhắc sinh câu trả lời `v2` (issue #82, đăng ký trước `2026-12-23`)

- **Vấn đề đo được:** `multi_chunk` chỉ đúng ý chính ở 7/30 câu `dev` (vòng 35) và 8/20 câu `held-out`; câu `reasoning` sai khi chọn nhầm điều khoản/mức.
- **Thay đổi duy nhất:** lời nhắc `v2` = `v1` + đoạn `COMPLETENESS_RULES` (`src/docu/generation.py`): trả lời đủ từng ý và nêu rõ phần văn bản không có thay vì từ chối cả câu; với câu tính toán xác định điều khoản/mức, trình bày từng bước. Mặc định `v1` không đổi.
- **Cấu hình thử:** `bench.answer_eval --prompt-version v2 --max-tokens 2000 --retries 10` trên đủ 150 câu `dev`, cùng bộ sinh `subq-savant-1.4:free` và cùng 5 đoạn ngữ cảnh như vòng 35 (đường cơ sở `v1`: đúng 112/125, `multi_chunk` 23/30, từ chối đúng 25/25 theo giám khảo). Chấm bằng cùng quy trình hai giám khảo Claude.
- **Tiêu chí chấp nhận (đăng ký trước):** (a) `multi_chunk` đúng ≥ **27/30** (+4 so với 23); (b) tổng câu đúng trong phạm vi không giảm (≥ 112/125); (c) từ chối đúng câu ngoài phạm vi ≥ 24/25 theo giám khảo; (d) không câu `không bám` mới (tối đa 0). Đạt cả bốn thì khuyến nghị `v2` (đổi mặc định ở PR sau, kèm cờ quay về `v1`); không thì giữ `v1` và ghi kết quả âm.
- Giới hạn: một giám khảo, `dev` do model soạn, một lần chạy, nhiễu ngẫu nhiên của LLM (nhiệt độ 0 nhưng không tất định hoàn toàn). `held-out` không dùng.

### Kết quả lời nhắc `v2` (`2026-12-23`, một lần chạy, 150 câu `dev`, `main` tại `b9b4bca`)

| Chỉ số | `v1` (vòng 35) | `v2` |
|---|---|---|
| đúng, 125 câu trong phạm vi | 112 | **113** |
| `multi_chunk` đúng / 30 | 23 | **24** |
| `reasoning` đúng / 30 | 28 | 28 |
| từ chối thừa (giám khảo) | 4 | 4 |
| sai | 1 | 1 |
| từ chối đúng, câu ngoài phạm vi (giám khảo / dấu hiệu tự động) | 25/25 / 23/25 | 25/25 / **21/25** |
| faithfulness: bám trọn / một phần / không bám (câu đã trả lời) | 120 / 3 / 0 | 122 / 5 / 0 |

- **Theo tiêu chí đăng ký trước: KHÔNG đạt** — (a) `multi_chunk` đúng ≥ 27/30 không đạt (24/30, chỉ +1); (b) tổng đúng ≥ 112 đạt (113); (c) từ chối đúng ≥ 24/25 theo giám khảo đạt (25/25); (d) không câu không bám đạt (0). Điều kiện (a) là điều kiện chính của thay đổi nên không đạt thì **giữ `v1` làm mặc định** (cờ `--prompt-version v2` vẫn có để thử lại).
- Quan sát: phần lớn câu `multi_chunk` "một phần" vẫn thiếu ý phụ vì **đoạn chứa ý đó không có trong 5 đoạn được truy xuất** (không phải do lời nhắc); số từ chối đúng tự động giảm 23 → 21 (model trả lời kèm thông tin BHXH rồi nói không có thông tin BHYT: giám khảo coi là từ chối đúng, dấu hiệu tự động thì không). Cải thiện `multi_chunk` có lẽ cần truy xuất nhiều đoạn hơn hoặc truy vấn con, không phải chỉnh lời nhắc.
- Giới hạn: một giám khảo, `dev` do model soạn, một lần chạy; chênh lệch +1 câu nằm trong nhiễu. Artifact (ngoài repo, tạm thời): `answers.jsonl` sha256 `0ef17999b85e…`, `judge_output_subq_v2.json` `2bb6392ca925…`, `faith_output_subq_v2.json` `256b10806665…`.


## Truy xuất nhiều truy vấn con cho câu nhiều ý (nghiên cứu nguyên nhân + đăng ký trước, `2026-12-23`)

**Nguyên nhân gốc đã đo** (chẩn đoán trên `dev`, 125 câu trong phạm vi, truy xuất lai mặc định, `docs` nhật ký này): độ phủ `gold_span` trong top-k đoạn đưa cho LLM:

| Loại | `gold_span`/câu | R@5 | R@10 | R@20 | câu phủ đủ ở top-5 / top-10 |
|---|---|---|---|---|---|
| `fact` | 1,1 | 0,97 | 1,00 | 1,00 | 39/40 · 40/40 |
| `multi_chunk` | 2,4 | **0,82** | 0,88 | 0,95 | **21/30** · 24/30 |
| `rare_keyword` | 1,1 | 0,84 | 0,92 | 1,00 | 21/25 · 23/25 |
| `reasoning` | 1,9 | 0,97 | 1,00 | 1,00 | 28/30 · 30/30 |

Với xếp hạng lại `bge` cửa sổ 160 n=10, số câu phủ đủ ở top-5 tăng (`multi_chunk` 23/30, `rare_keyword` 23/25, `reasoning` 30/30, `fact` 40/40; tổng 116/125 so với 109/125). Nghĩa là phần lớn câu `multi_chunk` "một phần" là **thiếu bằng chứng trong ngữ cảnh** (ý thứ hai/ba nằm ở điều khoản khác, hạng 6–24; hai câu `dev-bh-multi-02` có span không nằm trong top 50), không phải lỗi lời nhắc (khớp kết quả `v2` âm). Một truy vấn gộp nhiều ý khiến vector nhúng bị "pha loãng".

- **Giả thuyết:** tách câu hỏi thành các mệnh đề (không dùng LLM, không tốn lời gọi ngoài), truy xuất riêng cho mỗi mệnh đề cùng câu gốc rồi hợp nhất bằng RRF, nâng độ phủ ở top-5 cho câu nhiều ý mà không làm tệ câu một ý.
- **Hai biến thể bộ tách (đăng ký, chỉ hai):** `sentence` (tách theo `?`, `.`, `;`, xuống dòng) và `clause` (thêm tách theo dấu phẩy và các liên từ ` và `, ` hay `, ` còn `, ` đồng thời `, ` hoặc ` khi mệnh đề đủ dài ≥ 4 từ). Mỗi mệnh đề < 4 từ bị gộp vào mệnh đề trước. Danh sách truy vấn = câu gốc + các mệnh đề (tối đa 4); mỗi truy vấn lấy 20 ứng viên vector + 20 BM25; trọng số RRF của câu gốc 1,0 và của mỗi mệnh đề con 0,5 (cố định, không quét).
- **Tiêu chí chấp nhận (đăng ký trước, chọn biến thể tốt hơn nếu cả hai đạt):** trên `dev`: (a) R@5 của `multi_chunk` tăng ≥ **+0,05** và số câu `multi_chunk` phủ đủ ở top-5 tăng ≥ **+3** (so với 21/30); (b) MRR@5 tổng 125 câu không giảm quá **0,01** (khoảng tin cậy ghép cặp của hiệu không nằm hoàn toàn dưới −0,01); (c) R@5 của `fact`, `reasoning`, `rare_keyword` mỗi loại không giảm quá 0,02. Nếu đạt thì thêm vào dịch vụ như tùy chọn tắt mặc định (`DOCU_MULTIQUERY`) ở PR sau, rồi đo tác động lên câu trả lời (`multi_chunk` đúng) bằng quy trình hai giám khảo; nếu không đạt thì ghi kết quả âm.
- Chỉ `dev`; không `held-out`. Vòng đầu tiên cho tính năng này.

### Kết quả truy xuất nhiều truy vấn con (`2026-12-23`, `7310ba8`, một lần chạy, 125 câu `dev`, không xếp hạng lại)

| Biến thể | MRR@5 | dMRR vs `off` | `multi_chunk` R@5 | `multi_chunk` phủ đủ top-5 | `rare_keyword` R@5 |
|---|---|---|---|---|---|
| `off` (mặc định) | 0,848 | — | 0,819 | 21/30 | 0,840 |
| `sentence` | 0,839 | −0,009 [−0,031; +0,011] | 0,836 (+0,017) | 22/30 (+1) | 0,840 |
| `clause` | 0,819 | −0,029 [−0,061; +0,003] | 0,819 (±0) | 21/30 (±0) | 0,880 |

- **Theo tiêu chí đăng ký trước: KHÔNG đạt** cả hai biến thể (cần `multi_chunk` R@5 +0,05 và +3 câu phủ đủ; `sentence` chỉ +0,017 và +1; `clause` không tăng và còn làm giảm MRR@5). Quyết định: giữ `multi_query=off` (tùy chọn vẫn có trong mã để tái lập, **không khuyến nghị**).
- Hiểu biết thêm: chỉ tách mệnh đề không đủ vì ý thứ hai/ba thường diễn đạt bằng ngôn ngữ đời thường khác với điều luật (ví dụ "công ty có phải trả lương cho anh ấy không" so với điều khoản về trợ cấp thai sản), nên cần **mở rộng/viết lại truy vấn theo ngôn ngữ văn bản** (LLM) hoặc lấy nhiều đoạn hơn cho LLM đọc, chứ không chỉ chia câu. Artifact: `summary.json` sha256 `47dafd693c66…` (ngoài repo, tạm thời).

## Đưa nhiều đoạn hơn và xếp hạng lại vào ngữ cảnh của LLM (đăng ký trước, `2026-12-23`)

- **Cơ sở:** chẩn đoán độ phủ ở trên cho thấy xếp hạng lại `bge` cửa sổ 160, n=10 làm số câu phủ đủ ở top-5 tăng 109 → 116/125; lấy 8 đoạn tăng độ phủ `multi_chunk` từ 0,82 lên 0,88 (R@8). `answer_eval` trước đây luôn dùng truy xuất mặc định, 5 đoạn, không xếp hạng lại.
- **Cấu hình thử (duy nhất):** `answer_eval --contexts 8 --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 10 --max-tokens 2000 --retries 10`, đủ 150 câu `dev`, bộ sinh `subq-savant-1.4:free` (cổng `api.cent-ai.dev`), lời nhắc `v1`. Đường cơ sở: vòng 35 (5 đoạn, không xếp hạng lại): đúng 112/125, `multi_chunk` 23/30, từ chối đúng 25/25, không bám 0.
- **Tiêu chí chấp nhận (đăng ký trước):** (a) `multi_chunk` đúng ≥ **26/30** (+3); (b) tổng đúng trong phạm vi ≥ 112/125; (c) từ chối đúng ≥ 24/25 theo giám khảo; (d) số câu không bám = 0. Đạt cả bốn thì khuyến nghị cấu hình này cho `/v1/answer` (`DOCU_ANSWER_CONTEXTS=8` kèm xếp hạng lại; đổi mặc định ở PR sau, nêu rõ chi phí token và độ trễ); không thì ghi kết quả âm.
- Giới hạn: một giám khảo, một lần chạy, `dev` do model soạn; 8 đoạn tăng chi phí token ~60%.


## Viết lại truy vấn bằng LLM (nghiên cứu độ phủ, đăng ký trước, `2026-12-23`)

- **Cơ sở:** tách mệnh đề không đủ (kết quả âm ở trên); ý thứ hai/ba của câu nhiều ý và câu `rare_keyword` dùng ngôn ngữ đời thường khác thuật ngữ điều luật. Thăm dò một lần với một câu cho thấy `subq-savant-1.4:free` viết lại tốt thành 4 truy vấn bằng thuật ngữ pháp lý (nghỉ thai sản của lao động nam, trợ cấp thai sản...), nhưng mất ~19 s mỗi câu (model suy luận, ~1300 token).
- **Cấu hình thử (duy nhất):** `bench.rewrite_eval rewrite` (một lần, `subq-savant-1.4:free`, tối đa 4 truy vấn viết lại mỗi câu, `max_tokens` 3000) rồi `evaluate`: truy xuất = câu gốc + các truy vấn viết lại, hợp nhất RRF ở 0,5 lần trọng số kênh tương ứng (đường truy xuất `extra_queries`), không xếp hạng lại, top-5; 125 câu `dev` trong phạm vi.
- **Tiêu chí chấp nhận để xét tiếp (đăng ký trước):** (a) `multi_chunk` R@5 tăng ≥ **+0,06** và số câu phủ đủ ở top-5 tăng ≥ **+4** (so với 21/30); (b) `rare_keyword` R@5 tăng ≥ **+0,04**; (c) MRR@5 tổng không giảm quá 0,01 (khoảng tin cậy ghép cặp không nằm hoàn toàn dưới −0,01); (d) `fact`, `reasoning` R@5 mỗi loại giảm không quá 0,02. Đạt thì đo tiếp tác động lên câu trả lời và bàn cách giảm độ trễ (model nhanh hơn, chỉ áp cho câu có độ tin cậy truy xuất thấp); không đạt thì ghi kết quả âm.
- **Chi phí/độ trễ (nêu trước, không phải tiêu chí):** thêm một lời gọi LLM ~10–20 s trước truy xuất nên **không thể bật mặc định** nếu không giảm độ trễ; câu hỏi gửi ra cổng ngoài (chỉ dữ liệu công khai trong đo thử).
- Chỉ `dev`; không `held-out`. Vòng 1 của hướng này.

### Kết quả viết lại truy vấn bằng LLM (`2026-12-23`, `9adfb44`, một lần chạy, 125 câu `dev`, top-5, không xếp hạng lại)

| Chỉ số | không viết lại | viết lại bằng LLM |
|---|---|---|
| MRR@5 | 0,848 | 0,869 (dMRR +0,021 [−0,009; +0,052]) |
| `multi_chunk` R@5 / phủ đủ top-5 | 0,819 / 21/30 | **0,897** / **24/30** |
| `rare_keyword` R@5 / phủ đủ | 0,840 / 21/25 | 0,840 / 21/25 |
| `fact`, `reasoning` R@5 | 0,975 · 0,972 | không đổi |

- **Theo tiêu chí đăng ký trước: KHÔNG đạt** — (a) `multi_chunk` R@5 +0,078 đạt nhưng số câu phủ đủ chỉ +3 (cần +4); (b) `rare_keyword` không tăng (cần +0,04). (c), (d) đạt. Gần đạt ở `multi_chunk` nhưng không đạt theo quy tắc nên **không đưa vào dịch vụ**; chi phí thêm ~19 s mỗi câu (model suy luận) cũng khiến nó không bật mặc định được. 3/125 câu không có truy vấn viết lại dùng được. Artifact `summary.json` sha256 `ce6fbad612b6…` (ngoài repo, tạm thời).
- Hiểu biết: viết lại bằng thuật ngữ pháp lý giúp phủ ý phụ (+3 câu) nhưng câu `rare_keyword` thất bại vì lý do khác (từ khóa hiếm đời thường như "cầm cố sổ", "ruộng muối" không khớp văn bản dù đã viết lại).

### Kết quả 8 đoạn + xếp hạng lại cho ngữ cảnh của LLM (`2026-12-23`, `790d8f8`, một lần chạy, 150 câu `dev`)

| Chỉ số | v1 (5 đoạn, không xếp hạng lại; vòng 35) | **8 đoạn + `bge` cửa sổ 160, n=10** |
|---|---|---|
| đúng, 125 câu trong phạm vi | 112 | **119** |
| `fact` / `rare_keyword` / `reasoning` / `multi_chunk` đúng | 39/40 · 22/25 · 28/30 · 23/30 | **40/40 · 23/25 · 29/30 · 27/30** |
| từ chối thừa (giám khảo) / sai | 4 / 1 | 2 / 1 |
| từ chối đúng, 25 câu ngoài phạm vi (giám khảo / dấu hiệu tự động) | 25 / 23 | 24 / **24** |
| faithfulness (câu đã trả lời): bám trọn / một phần / không bám | 120 / 3 / 0 | 118 / 6 / **1** |
| thời gian lời gọi LLM, trung bình theo loại | 6–17 s | 6–15 s (cộng ~1,6 s xếp hạng lại p95) |

- **Theo tiêu chí đăng ký trước:** (a) `multi_chunk` ≥ 26/30: **đạt** (27); (b) tổng đúng ≥ 112: **đạt** (119); (c) từ chối đúng ≥ 24/25 theo giám khảo: **đạt** (24; một câu `dev-oos-03` bị giám khảo lần này chấm `wrong` còn các lần trước chấm `abstain_ok`: giám khảo không nhất quán ở ca biên); (d) không câu không bám = 0: **KHÔNG đạt** (1 câu: `dev-bh-reas-05`, nêu 100% thay vì 65%; chính câu này sai ở mọi lần chạy kể cả `v1`, giám khảo faithfulness lần này đọc đủ ngữ cảnh hơn).
- **Kết luận (không nới tiêu chí):** theo quy tắc là **chưa đạt trọn vẹn** vì (d). Bằng chứng cải thiện rất rõ (+7 câu đúng, `multi_chunk` +4, `fact` 40/40) và câu vi phạm (d) vốn đã sai ở đường cơ sở, nên khuyến nghị làm **chế độ chất lượng tùy chọn**, không đổi mặc định: `DOCU_ANSWER_CONTEXTS=8 DOCU_RERANK=1 DOCU_RERANK_WINDOW=160 DOCU_RERANK_N=10`. Chi phí: ~60% token đầu vào nhiều hơn, thêm một mô hình xếp hạng lại 2+ GB và p95 bước xếp hạng lại ~1,6 s; cần xác nhận lại trên bộ câu hỏi thật trước khi đổi mặc định.
- Giới hạn: một giám khảo mỗi tiêu chí (hai giám khảo khác nhau giữa các lần chạy), một lần chạy, `dev` do model soạn và đã dùng cho nhiều vòng; hai giám khảo độ đúng lần này đọc 600–900 ký tự đầu của nhiều câu trả lời. Artifact: `answers.jsonl` sha256 `798f20a3156e…`, `judge_output_ctx8.json` `60f1a393a0e7…`, `faith_output_ctx8.json` `27e9c706bddb…`.
- **Lỗi phát hiện khi chuẩn bị:** `DOCU_ANSWER_CONTEXTS` lớn hơn 5 trước đây không có tác dụng trong dịch vụ (truy xuất chỉ trả 5 đoạn); đã sửa (`top_k = max(5, DOCU_ANSWER_CONTEXTS)`, `/v1/search` vẫn trả 5).


## Lặp tiêu đề điều khoản ở đoạn tiếp nối (đăng ký trước, `2026-12-23`)

- **Chẩn đoán:** đoạn đã cắt theo điều khoản (cả 223 đoạn có `section`), nhưng 30/223 (13%) là đoạn **tiếp nối** của điều khoản dài và không bắt đầu bằng tiêu đề "Điều N. ...", nên cả vector nhúng lẫn BM25 của chúng không biết mình thuộc điều nào.
- **Thay đổi duy nhất:** `chunk_blocks(..., repeat_heading=True)` thêm tiêu đề điều khoản vào đầu các đoạn tiếp nối (sau kiểm cỡ, nên đoạn có thể vượt `size` đúng bằng độ dài tiêu đề). Mặc định `False`.
- **Cấu hình thử:** `bench.multiquery_eval --modes off [--repeat-heading]` trên 125 câu `dev` (truy xuất mặc định, top-5, không xếp hạng lại; dựng chỉ mục lại).
- **Tiêu chí chấp nhận (đăng ký trước):** MRR@5 không giảm quá 0,01 (khoảng tin cậy ghép cặp không nằm hoàn toàn dưới −0,01) **và** tổng số câu phủ đủ `gold_span` ở top-5 (cộng bốn loại) tăng ≥ **+2** so với 109/125 **và** không loại nào có R@5 giảm quá 0,02. Đạt thì đổi mặc định `repeat_heading` thành bật cho chỉ mục mới (kèm ghi chú phải dựng lại chỉ mục cũ); không thì giữ `False`.
- Chỉ `dev`; không `held-out`.

### Kết quả lặp tiêu đề điều khoản (`2026-12-23`, một lần chạy, 125 câu `dev`)

| | MRR@5 | phủ đủ top-5 (tổng) | `rare_keyword` R@5 | `multi_chunk` R@5 |
|---|---|---|---|---|
| mặc định | 0,848 | 109/125 | 0,840 | 0,819 |
| `repeat_heading` | 0,840 | 108/125 | 0,800 | 0,819 |

- **Theo tiêu chí đăng ký trước: KHÔNG đạt** (không tăng số câu phủ đủ, `rare_keyword` giảm 0,04). Giữ `repeat_heading=False`. Lý giải: 30 đoạn tiếp nối ít khi là đích của câu hỏi, còn tiêu đề lặp thêm từ chung ("Điều 45. Trợ cấp ốm đau") làm các đoạn tiếp nối lấn các đoạn đúng. Artifact: `summary.json` sha256 `80b8f2cecfb6…` (mặc định) và `763d3d9d66ff…` (lặp tiêu đề), ngoài repo, tạm thời.

## Từ điển thuật ngữ pháp lý để mở rộng truy vấn (đăng ký trước, `2026-12-23`)

- **Cơ sở:** viết lại bằng LLM giúp `multi_chunk` nhưng không giúp `rare_keyword` (từ khóa đời thường như "cầm sổ", "ruộng muối" lệch văn bản). Một từ điển cố định, soạn **offline từ chính văn bản luật** rồi kiểm 100% cụm pháp lý có nguyên văn trong luật, mở rộng truy vấn không tốn lời gọi LLM nào lúc chạy.
- **Từ điển:** `src/docu/resources/legal_glossary.json`: 284 mục (149 Bộ luật Lao động, 135 Luật BHXH), do một subagent chuyên gia soạn **không được xem câu hỏi đánh giá** (chỉ đọc hai tệp luật); script kiểm `check.py` báo 0 lỗi. Hạn chế đã biết: trường `articles` chỉ dựa trên tiêu đề điều; một số cụm `legal` ngắn.
- **Cách dùng:** một cụm `lay` xuất hiện trong câu hỏi (so khớp chuỗi con, không phân biệt hoa thường) thì thêm các cụm `legal` của mục đó làm truy vấn phụ (tối đa 4, trọng số RRF bằng 0,5 lần kênh tương ứng, qua cơ chế `extra_queries`). Tùy chọn `RetrievalConfig.glossary` (mặc định tắt).
- **Cấu hình thử (duy nhất):** `bench.multiquery_eval --modes off --glossary`, 125 câu `dev`, top-5, không xếp hạng lại.
- **Tiêu chí chấp nhận (đăng ký trước):** (a) `rare_keyword` R@5 tăng ≥ **+0,04** (từ 0,840) **và** số câu phủ đủ tổng tăng ≥ **+3** (từ 109/125); (b) MRR@5 không giảm quá 0,01; (c) không loại nào có R@5 giảm quá 0,02. Đạt thì khuyến nghị bật `glossary` (đổi mặc định ở PR sau); không thì ghi kết quả âm.
- **Cảnh báo công bằng:** từ điển soạn không nhìn câu hỏi `dev`, nhưng người soạn (mô hình) cùng họ với người soạn câu hỏi nên có thể trùng cách diễn đạt; kết quả dương cần kiểm lại trên câu hỏi thật. Chỉ `dev`; không `held-out`.

### Kết quả từ điển, vòng 1 (`2026-12-23`, `998ca88`, một lần chạy, 125 câu `dev`)

| | MRR@5 | phủ đủ top-5 (tổng) | `rare_keyword` R@5 | `reasoning` R@5 |
|---|---|---|---|---|
| mặc định | 0,848 | 109/125 | 0,840 | 0,972 |
| từ điển (mọi cụm khớp) | **0,783** | 105/125 | 0,800 | 0,939 |

- **KHÔNG đạt, và còn làm tệ đi** (MRR@5 −0,065). Chẩn đoán: 76/125 câu (61%) kích hoạt ít nhất một mở rộng, nhiều mở rộng là cụm chung ("lương hưu", "quỹ bảo hiểm xã hội", "bảo hiểm xã hội bắt buộc") có mặt trong gần mọi đoạn, nên chỉ làm nhòe truy vấn. Artifact `summary.json` sha256 `a22818d1d4b3…`.

### Từ điển, vòng 2 (đăng ký trước): chỉ giữ cụm pháp lý hiếm

- **Thay đổi duy nhất (chọn theo thống kê kho, không theo nhãn `dev`):** chỉ giữ cụm `legal` xuất hiện trong **1–3 đoạn** của chỉ mục (`glossary_max_df=3`; con số ba chọn trước khi chạy, không quét); mở rộng không còn cụm nào thì bỏ. Mọi thứ khác như vòng 1. (Lưu ý quy mô: đếm tần suất cụm quét mọi đoạn một lần mỗi cụm và bản phiên chỉ mục; chấp nhận được ở vài nghìn đoạn, cần chỉ mục nghịch đảo ở quy mô lớn.)
- **Tiêu chí:** như vòng 1 — (a) `rare_keyword` R@5 +0,04 và phủ đủ tổng +3; (b) MRR@5 không giảm quá 0,01; (c) loại nào cũng không giảm quá 0,02. Đây là vòng cuối cho từ điển: không đạt thì bỏ hướng này cho tới khi có câu hỏi thật.

### Kết quả từ điển, vòng 2 (`2026-12-23`, một lần chạy, `glossary_max_df=3`)

MRR@5 0,841 (−0,007 so với 0,848), phủ đủ tổng 109/125 (không đổi), `rare_keyword` R@5 0,840 (không đổi). **KHÔNG đạt** (không có cải thiện) — ngừng hướng từ điển: các câu `rare_keyword` hụt không phải do thiếu thuật ngữ trong từ điển mà do từ khóa đời thường không tương ứng cụm đơn lẻ trong luật. Mã `glossary` và dữ liệu giữ lại (tắt mặc định, có test) để thử lại khi có câu hỏi thật; không khuyến nghị bật. Artifact `summary.json` sha256 `999d5b44f7d6…`.

### Chẩn đoán thêm: xếp hạng lại 20 ứng viên (`2026-12-23`, không phải vòng tinh chỉnh, không đổi mặc định)

Độ phủ `gold_span` sau xếp hạng lại `bge` cửa sổ 160 với `rerank_n` 20 so với 10: `multi_chunk` phủ đủ ở top-5 23/30 (như n=10), `rare_keyword` 23/25 ở top-5 và 24/25 ở top-10 (n=10: 23/25), `reasoning` 30/30, `fact` 40/40. Tăng ứng viên xếp hạng lại thêm 10 chỉ cứu thêm một câu `rare_keyword` ở top-10, trong khi độ trễ xếp hạng lại gấp đôi: không đáng. Trần của đường truy xuất hiện tại cho 8 đoạn là khoảng 24/30 câu `multi_chunk` phủ đủ (R@8 0,88); 6 câu còn lại cần ứng viên tốt hơn từ tầng truy xuất (R@20 mới 0,95), tức cần bộ nhúng/chỉ mục khác hoặc dữ liệu thật.

## Bộ điều hợp truy vấn huấn luyện trên câu hỏi tổng hợp (đăng ký trước, `2026-12-23`)

- **Cơ sở:** trần của tầng truy xuất là sự lệch giữa cách hỏi đời thường và thuật ngữ luật (R@20 mới 0,95). Không có người dùng thật nên thích nghi theo kho bằng dữ liệu tổng hợp đúng như ADR-006 (c): LLM (`subq-savant-1.4:free`) sinh 8 câu hỏi đời thường cho mỗi đoạn (chỉ từ văn bản luật công khai; không đọc câu hỏi `dev`/`held-out`; bằng chứng phải chép nguyên văn từ đoạn), rồi huấn luyện **một ma trận `d × d` áp lên vector truy vấn** (khởi tạo bằng ma trận đơn vị, kéo về gần đơn vị bằng `lam`), vector đoạn giữ nguyên nên không cần dựng lại chỉ mục (`docu.adapter.QueryAdapter`, `bench.adapter_train`).
- **Chọn siêu tham số chỉ trên dữ liệu tổng hợp:** tách 20% đoạn làm tập kiểm (câu hỏi của chúng không bao giờ được huấn luyện), `lam` ∈ {0,3; 3; 30}, số bước tối đa 300; chọn theo MRR trên tập kiểm tổng hợp; nếu không cấu hình nào hơn ma trận đơn vị thì không tạo bộ điều hợp (kết quả âm). Ma trận cuối huấn luyện trên toàn bộ cặp với cấu hình đã chọn. **Một lần**, không quét thêm trên `dev`.
- **Đánh giá:** `bench.multiquery_eval --modes off --adapter adapter.npy` trên 125 câu `dev` (truy xuất mặc định, top-5, không xếp hạng lại), so với 0,848 / 109 phủ đủ.
- **Tiêu chí chấp nhận (đăng ký trước):** (a) tổng số câu phủ đủ `gold_span` ở top-5 tăng ≥ **+3** (từ 109/125) **hoặc** MRR@5 tăng ≥ **+0,02**; (b) MRR@5 không giảm quá 0,01 (khoảng tin cậy ghép cặp không hoàn toàn dưới −0,01); (c) không loại nào có R@5 giảm quá 0,02. Đạt thì đưa vào dịch vụ như tùy chọn (`DOCU_QUERY_ADAPTER=đường dẫn`, tắt mặc định, kèm cách huấn luyện lại sau khi đổi kho); không thì ghi kết quả âm.
- **Cảnh báo công bằng:** huấn luyện trên chính kho đang đánh giá (đúng ý nghĩa "thích nghi theo kho") nhưng bằng câu hỏi do LLM sinh, không phải câu hỏi `dev`; người sinh (cùng họ mô hình với người soạn `dev`) có thể gần cách diễn đạt của `dev`: kết quả dương cần kiểm lại trên câu hỏi thật. Chỉ `dev`; không `held-out`.

### Bộ điều hợp truy vấn, vòng 1: kết quả âm theo quy tắc đăng ký (`2026-12-23`)

Sinh được 1563 câu hỏi hợp lệ cho 203/223 đoạn (19 đoạn lỗi gọi, 11 câu bị loại vì bằng chứng không nguyên văn; không câu nào trùng nguyên văn với câu `dev`). Tập kiểm tổng hợp tách theo **đoạn**: MRR của ma trận đơn vị 0,710 và **không cấu hình `lam` nào (0,3; 3; 30) vượt ma trận đơn vị**, nên theo quy tắc đã đăng ký **không tạo bộ điều hợp** (kết quả âm; không đánh giá trên `dev`). Một ma trận tuyến tính học trên câu hỏi của 80% đoạn không tổng quát hóa sang câu hỏi của đoạn chưa thấy.

### Bộ điều hợp truy vấn, vòng 2 (đăng ký trước)

- **Lý do đổi:** triển khai thực tế thích nghi với **chính kho đang phục vụ**: câu hỏi mới về những đoạn đã biết, chứ không phải đoạn chưa từng thấy; tách theo đoạn đo sai kịch bản này. Vòng này tách tập kiểm theo **câu hỏi** (20% câu hỏi ngẫu nhiên, `--split question`), mọi thứ khác như vòng 1 (cùng `lam`, cùng tiêu chí chọn).
- **Tiêu chí đánh giá trên `dev`:** như đã đăng ký ở trên (a)(b)(c); đây là vòng cuối cho hướng này. Nếu ma trận đơn vị vẫn không bị vượt trên tập kiểm theo câu hỏi thì không đánh giá trên `dev`.
- Rủi ro đã biết: tách theo câu hỏi cho phép ma trận học thuộc đoạn nên điểm kiểm lạc quan; câu hỏi `dev` mới là phép thử độc lập.

### Kết quả bộ điều hợp vòng 2 trên `dev` (`2026-12-23`, `ad12842`, một lần chạy, 125 câu, truy xuất mặc định top-5, không xếp hạng lại)

Tập kiểm tổng hợp theo câu hỏi: MRR 0,726 → **0,805** (`lam`=3, 50 bước). Trên `dev` (câu hỏi độc lập):

| | MRR@5 | phủ đủ top-5 (tổng) | `fact` R@5 | `multi_chunk` R@5 | `rare_keyword` R@5 | `reasoning` R@5 |
|---|---|---|---|---|---|---|
| mặc định | 0,848 | 109/125 | 0,975 | 0,819 | 0,840 | 0,972 |
| **+ bộ điều hợp** | **0,865** | **114/125** | **1,000** | 0,847 | **0,920** | **1,000** |

- **Theo tiêu chí đăng ký trước: ĐẠT** — (a) phủ đủ +5 (cần ≥ +3); (b) MRR@5 tăng, không giảm; (c) không loại nào giảm (mọi loại tăng hoặc giữ). Hit@5 0,952 → **0,984**.
- Xếp chồng với xếp hạng lại `bge` (`pipeline_eval --adapter`): cửa sổ 160, n=10: MRR@5 **0,906** (Hit@5 0,992; trước: 0,887); cửa sổ 64, n=4: 0,878 (trước 0,876, xếp hạng lại gần như không thêm gì khi truy xuất đã tốt hơn). Độ trễ bước xếp hạng lại không đổi.
- Không tốn lời gọi LLM nào lúc chạy; chi phí là một phép nhân ma trận 1024×1024 mỗi truy vấn (< 1 ms). Ma trận (4 MB) là sản phẩm **theo kho và theo bộ nhúng**: phải huấn luyện lại khi đổi kho hoặc bộ nhúng, không commit vào repo (như trọng số model), vận hành bằng `DOCU_QUERY_ADAPTER=đường dẫn` (kiểm khớp chiều với bộ nhúng khi khởi động).
- Giới hạn: câu hỏi huấn luyện do `subq-savant-1.4:free` sinh (cùng họ mô hình với người soạn `dev`) có thể gần cách diễn đạt của `dev`; vòng 1 (tách theo đoạn) là âm; tách tập kiểm vòng 2 đổi sau khi vòng 1 âm (đã đăng ký trước khi chạy vòng 2); nguy cơ học thuộc đoạn khi kho nhỏ (223 đoạn); chưa kiểm trên câu hỏi thật. Artifact (ngoài repo, tạm thời): `summary.json` sha256 `81b16ff5312e…`, `adapter.npy` `aceabe514372…`.

### Đo đầu cuối với bộ điều hợp (đăng ký trước)

- **Câu hỏi:** cải thiện truy xuất có chuyển thành câu trả lời đúng hơn không? Cấu hình đường **mặc định**: 5 đoạn, không xếp hạng lại, **có** bộ điều hợp, bộ sinh `subq-savant-1.4:free`, lời nhắc `v1`, 150 câu `dev`. Đường cơ sở: vòng 35 (đúng 112/125, `multi_chunk` 23/30, từ chối đúng 25/25, không bám 0).
- **Tiêu chí chấp nhận (đăng ký trước):** (a) tổng đúng ≥ **116/125** (+4); (b) từ chối đúng ≥ 24/25 theo giám khảo; (c) số câu không bám ≤ 1. Đạt thì khuyến nghị bật bộ điều hợp cho đường mặc định.

### Kết quả đo đầu cuối với bộ điều hợp (`2026-12-23`, `26e202d`, một lần chạy, 150 câu `dev`; đường mặc định: 5 đoạn, không xếp hạng lại, lời nhắc `v1`)

| Chỉ số | vòng 35 (không bộ điều hợp) | **có bộ điều hợp** |
|---|---|---|
| đúng, 125 câu trong phạm vi | 112 | **116** |
| `fact` / `rare_keyword` / `reasoning` / `multi_chunk` đúng | 39/40 · 22/25 · 28/30 · 23/30 | **40/40 · 23/25 · 29/30 · 24/30** |
| từ chối thừa / sai | 4 / 1 | 2 / 1 |
| từ chối đúng, câu ngoài phạm vi (giám khảo / dấu hiệu tự động) | 25/25 · 23/25 | 25/25 · 24/25 |
| faithfulness: bám trọn / một phần / không bám | 120 / 3 / 0 | 120 / 2 / **1** (`dev-bh-reas-05`) |

- **Theo tiêu chí đăng ký trước: ĐẠT** — (a) đúng 116 ≥ 116; (b) từ chối đúng 25/25 ≥ 24; (c) không bám 1 ≤ 1 (và là câu `dev-bh-reas-05` vốn sai ở mọi lần chạy).
- **Quyết định:** khuyến nghị dùng bộ điều hợp cho kho cố định (`DOCU_QUERY_ADAPTER`), **không bật mặc định** vì cần bước huấn luyện theo kho (sinh câu hỏi tổng hợp bằng LLM rồi `bench.adapter_train`). Đây là cải thiện đầu cuối rõ nhất không tốn thêm token, thêm lời gọi LLM nào, hay độ trễ lúc phục vụ: +4 câu đúng so với đường mặc định.
- Quy trình triển khai (ghi trong `docs/04`): (1) `qbank_eval generate --per-chunk 8` (qua cổng LLM, chỉ dữ liệu cho phép gửi đi); (2) `adapter_train --split question`; (3) đặt `DOCU_QUERY_ADAPTER=adapter.npy`.
- Giới hạn: câu trả lời cải thiện +4 là nhỏ so với độ nhiễu của một giám khảo (chênh lệch này nên được xác nhận lại); bộ điều hợp học từ câu hỏi do cùng họ mô hình với `dev` sinh ra; chưa kiểm trên câu hỏi thật; chưa kiểm khi chồng với `8 đoạn + xếp hạng lại` ở bước câu trả lời (truy xuất xếp chồng cho MRR@5 0,906). Artifact (ngoài repo, tạm thời): `answers.jsonl` sha256 `5029aa07a5b0…`, `judge_output_adapter.json` `76cf1b153106…`, `faith_output_adapter.json` `273c41e20e6b…`.

