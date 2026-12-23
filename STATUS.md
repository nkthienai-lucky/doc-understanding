# STATUS — Trạng thái Triển khai & Benchmark Ledger (`doc-understanding`)

> **Quy tắc bất biến:** Mọi ô trong **Benchmark Ledger** dưới đây **tuyệt đối không được điền số ước lượng**. Toàn bộ chỉ số khởi tạo là `TBD` và chỉ được cập nhật sau khi chạy script kiểm chứng thực tế kèm **Git SHA**, **Hardware Profile** và đường dẫn artifact JSON/Log tái lập. Số liệu trong [docs/research/](./docs/research/) là nghiên cứu trước khi code, **không** chép sang đây.

Last updated: `2026-12-23` (chốt máy mục tiêu CPU AVX2 và đo lại, mã `0c04770`; số đo `dev` đầu tiên vào Ledger §2.1–2.2; khởi tạo repo `2026-12-20`; sửa theo [audit 2026-12-20](./docs/audits/2026-12-20-AUDIT-REPORT.md))

---

## 1. Trạng thái Milestone (`M0–M5`)

| Milestone | Phạm vi chính | Trạng thái | Điều kiện hoàn thành (Exit Gate) |
|---|---|---|---|
| **M0** | Khởi tạo repo: `README`, `STATUS` (toàn `TBD`), `LESSONS`, `CONVENTIONS`, `AGENTS`, `docs/01..03`, `docs/adr/ADR-001..009` (Accepted 001, 002, 005, 007; còn lại Proposed), `docs/research/R01..R04`, `docs/audits/`, `ops/verify.sh` docs gate, CI, mẫu PR | **In progress** | `./ops/verify.sh` PASS, CI xanh trên `main`; chủ repo trả lời các câu hỏi mở ở §3 và duyệt (hoặc sửa) ADR-001..009 |
| **M1** | Bộ đánh giá + baseline mốc A trên một máy: `dev` 100–200 câu thật + `held-out` riêng + `train` theo quy trình ở [docs/03 §3](./docs/03-EVALUATION-AND-BENCHMARKS.md#3-quy-trình-tạo-bộ-câu-hỏi) ([docs/03 §2](./docs/03-EVALUATION-AND-BENCHMARKS.md#2-các-tập-dữ-liệu)), chuẩn hóa tiếng Việt (ADR-007), phân tích PDF tiếng Việt, BM25 âm tiết + cặp âm tiết, embedding int8, RRF, xếp hạng lại 20 đoạn; cổng `verify.sh` mở rộng (`ruff`, `mypy --strict`, `pytest`) | **In progress** (`2026-12-21`): đã chép lõi docs-qa, harness mốc gốc, **pipeline truy xuất + dịch vụ HTTP chạy được** (`docu.pipeline`, `docu.service`, Docker đã build và chạy thử; trên CPU AVX2: 7,5 QPS với kho 223 đoạn, 3,2 QPS ở 500 nghìn đoạn tổng hợp, [số đo](./docs/benchmarks/2026-12-23-cpu-avx2.md)), bộ tài liệu đã chốt (luật lao động, [eval/CORPUS-MANIFEST.md](./eval/CORPUS-MANIFEST.md)); Ledger đã có số trên `dev` do model soạn (ADR-010); **chưa có `dev` do người viết**; đã đo Hit@5/MRR@5, Recall@20, nDCG@10 trên `dev` do model soạn (xem Ledger). Số thử: [docs/benchmarks/](./docs/benchmarks/) | Recall@20, nDCG@10, Hit@1 mốc A trên `dev` và p95 mốc A trên máy mục tiêu ghi vào Ledger; ngưỡng ở [docs/03 §7](./docs/03-EVALUATION-AND-BENCHMARKS.md#7-ngưỡng-chấp-nhận-điền-ở-cuối-m1-trước-vòng-tinh-chỉnh-đầu-tiên) được điền trước vòng tinh chỉnh đầu tiên |
| **M2** | Chọn reranker trên đúng máy sẽ thuê (10/15/20 đoạn, int8 và float32 trên CPU AVX2), sinh câu hỏi tại lúc nạp (ADR-006), thử reranker-reader (ADR-008) + LambdaMART lọc ứng viên | **Started** (`2026-12-23`): đã chọn cấu hình xếp hạng lại trên `dev` (`bge-reranker-v2-m3`, cửa sổ 160, `rerank_n` 10: nDCG@10 và MRR@5 tốt hơn có ý nghĩa thống kê, nhưng p95 truy xuất 5,7–8 s trên VM không AMX nên chưa đạt ngân sách), int8 cho bộ nhúng không đạt tiêu chí, ngân hàng câu hỏi (ADR-006) không đạt tiêu chí đăng ký trước; chưa thử reranker-reader (ADR-008) và LambdaMART; **chưa đo trên máy mục tiêu** | Reranker được chọn vừa ngân sách `≤ 250 ms` p95 và không giảm nDCG@10 quá ngưỡng ở [docs/03 §7](./docs/03-EVALUATION-AND-BENCHMARKS.md#7-ngưỡng-chấp-nhận-điền-ở-cuối-m1-trước-vòng-tinh-chỉnh-đầu-tiên) |
| **M3** | LLM stream sau mốc A (Qwen3-1.7B / 4B / Vi-Qwen2-3B-RAG, Q4_0, llama.cpp) + trích dẫn ép bằng grammar, giải mã suy đoán chép từ ngữ cảnh (ADR-009) | **Started** (`2026-12-21`): có `/v1/answer/stream` (SSE hai nhịp) và kiểm đường ống với LLM cục bộ; TTFT trên CPU 4 vCPU là 7–45 s tùy số đoạn, nên LLM đi qua gateway (ADR-004); đã đo độ đúng, faithfulness và từ chối đúng trên `dev` qua cổng ngoài (đo thử; Ledger); chưa đo TTFT p95 qua cổng nội bộ | TTFT p95 đo ở 1 / 8 / 32 người dùng; faithfulness và tỉ lệ từ chối đúng trên `dev` |
| **M4** | Bộ đệm theo khóa quyền (ADR-005) + ngân hàng câu hỏi soạn sẵn + bộ định tuyến "có cần LLM không" | **Started** (`2026-12-23`): bộ đệm câu trả lời theo khóa quyền cho `/v1/answer` và `/v1/answer/stream` (có test an toàn, đo tải với bộ sinh giả: [số đo](./docs/benchmarks/2026-12-23-answer-cache-load.md)); bộ định tuyến "dừng ở mốc A" luật đơn giản và ngân hàng câu hỏi **không đạt** tiêu chí đăng ký trước (Ledger); **chưa có số trúng/trả sai trên câu hỏi thật** | Tỉ lệ trúng **và** tỉ lệ trả sai của bộ đệm, tỉ lệ dừng ở mốc A **và** tỉ lệ dừng sai, so với một luật đơn giản; cần lượng câu hỏi thật từ một đợt dùng thử (chưa có kế hoạch, xem Q12) |
| **M5** | Kiểm tra tải và mở rộng ngang theo mức quy mô đã chốt ở §3 | **Started** (`2026-12-23`): đã đo 500 nghìn đoạn, chia mảnh theo tenant, bản sao và đường trả lời có bộ đệm (benchmarks); chưa đo ở QPS cao điểm đã chốt trên máy mục tiêu; `held-out` **đã chạy một lần** (`2026-12-23`, xem Ledger) | p95 mốc A dưới ngưỡng ở QPS cao điểm đã chốt (kiểm thử vòng mở); `held-out` chạy **một lần duy nhất cho cả dự án**, tại đây |

## 2. Benchmark Ledger (Verified Real Measurements)

### 2.1. Chất lượng tìm kiếm và trả lời

| Chỉ số | Bộ dữ liệu / Split | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|
| Hit@5 / MRR@5, truy xuất mặc định (lai + RRF, không xếp hạng lại), 125 câu trong phạm vi, trúng khi đoạn trả về chứa `gold_span` | `dev` do model soạn ([ADR-010](./docs/adr/ADR-010-bo-dev-held-out-do-subagent-soan.md)) | **0,952 / 0,852** | `3f44faa`; `bench.pipeline_eval`; Hardware Profile ở §2.2; `summary.json` sha256 `e67fe3e0…` (tệp ngoài repo, tạm thời) |
| Như hàng đầu nhưng **câu hỏi đã bỏ dấu** (`dev-unaccented`: `strip_accents` trên `text`), khôi phục dấu bằng thống kê kho (ADR-007, `unigram_weight` 1,5) | `dev` do model soạn | không xếp hạng lại **0,952 / 0,824**; có xếp hạng lại `mMiniLMv2` 0,960 / 0,824 | `27f7158`; `bench.pipeline_eval --also-unaccented`; `summary.json` sha256 `b50e14203dcf…` (tệp ngoài repo, tạm thời); lần chạy này cho cả câu có dấu 0,952 / 0,852 (như hàng đầu) |
| Như trên, `rerank_n` 10: vòng 2 tinh chỉnh trên `dev` ([nhật ký](./docs/benchmarks/2026-12-22-dev-tuning-rounds.md)) | `dev` do model soạn | 0,968 / **0,902**; dMRR so với không xếp hạng lại **+0,050 [+0,021; +0,083]**; so với `rerank_n` 6: +0,015; p95 truy xuất 8,0 s trên VM không AMX. **Đạt tiêu chí đăng ký trước**; tùy chọn khuyến nghị, không đổi mặc định | `5fac408`; `bench.pipeline_eval --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 10`; `summary.json` sha256 `eff4a7d30086…` (tệp ngoài repo, tạm thời) |
| Như trên, xếp hạng lại `bge-reranker-v2-m3` chấm cửa sổ 160 từ, `rerank_n` 6 (47% câu): vòng 1 tinh chỉnh trên `dev` ([nhật ký](./docs/benchmarks/2026-12-22-dev-tuning-rounds.md)) | `dev` do model soạn | 0,960 / **0,887**; dMRR so với không xếp hạng lại **+0,034 [+0,010; +0,060]** (loại trừ 0); không dấu 0,968 / 0,866 (dMRR +0,042). **Tùy chọn khuyến nghị**, không đổi mặc định (p95 truy xuất 5,7 s trên VM không AMX) | `bdc5bb5`; `bench.pipeline_eval --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 6 --also-unaccented`; `summary.json` sha256 `82d9099a05de…` (tệp ngoài repo, tạm thời) |
| Như trên, thêm xếp hạng lại `mMiniLMv2` (cấu hình mã mặc định khi bật) | `dev` do model soạn | 0,960 / 0,862; dMRR so với không xếp hạng lại **+0,010 [−0,009; +0,030]** (chưa có ý nghĩa thống kê) | `3f44faa`; cùng lần chạy |
| Bộ định tuyến "dừng ở mốc A" (đồng ý hai nhánh + cosine top-1 ≥ `tau`; kiểm chéo 2 nửa) | `dev` do model soạn, 150 câu (25 ngoài phạm vi) | dừng 16,5% và dừng sai 8,2% trong số câu dừng: **không đạt** tiêu chí đăng ký trước (≥ 20% và ≤ 7%); không thêm vào dịch vụ. Top-1 chứa đáp án ở 72% câu trong phạm vi | `6fca45a`; `bench.router_eval`; `summary.json` sha256 `26b85236f5dd…` (tệp ngoài repo, tạm thời) |
| Ngân hàng câu hỏi (ADR-006) làm kênh RRF thứ ba (658 câu hỏi sinh bởi `subq-savant-1.4:free`, trọng số 1,0) | `dev` do model soạn, 125 câu trong phạm vi | MRR@5 0,848 → 0,862; ΔMRR **+0,014 [−0,016; +0,044]**: **không đạt** tiêu chí đăng ký trước (khoảng tin cậy chứa 0); không thêm vào dịch vụ | `a73a327`; `bench.qbank_eval`; `summary.json` sha256 `0a34d261c955…` (tệp ngoài repo, tạm thời) |
| Recall@20 (tầng ứng viên, tỉ lệ `gold_span` có trong 20 đoạn đầu; không xếp hạng lại) | `dev` do model soạn, 125 câu trong phạm vi | **0,987** (một lần chạy) | `b76c268`; `bench.depth_eval`; `summary.json` sha256 `dfdce9db04ac…` (tệp ngoài repo, tạm thời) |
| nDCG@10 (liên quan nhị phân theo `gold_span`; sau xếp hạng lại `bge-reranker-v2-m3` cửa sổ 160, `rerank_n` 10) | `dev` do model soạn, 125 câu | **0,827** so với 0,793 khi không xếp hạng lại; Δ **+0,034 [+0,015; +0,055]** (bootstrap ghép cặp). Đoạn lý tưởng giả định số đoạn liên quan bằng số `gold_span` (có thể làm nDCG thấp hơn thực tế) | `b76c268`; `bench.depth_eval`; cùng `summary.json` |
| Như trên, mẫu lớn hơn nhưng không phân tầng: 102 câu trong phạm vi đầu tiên (`fact` 40, `rare_keyword` 25, `reasoning` 30, `multi_chunk` 7; lần chạy 150 câu dừng vì hết hạn mức) | `dev` do model soạn | đúng 89/102 (87%), một phần 6, sai 5, từ chối thừa 2; faithfulness bám trọn 94/101 (93%), không bám 3. Sai chủ yếu ở `reasoning`. Mẫu lệch về `fact`, một giám khảo | `5895b14`; `bench.answer_eval`; `answers.jsonl` sha256 `97555b7c7181…`, `judge_output_q38full.json` `656943f2af05…`, `faith_output_q38full.json` `4aa122f12c84…` (tệp ngoài repo, tạm thời) |
| Câu trả lời LLM ngoài (đo thử, `subq-savant-1.4:free` qua `api.cent-ai.dev`, ngoại lệ ADR-004 theo chỉ đạo của chủ repo, chỉ dữ liệu công khai): độ đúng / faithfulness / từ chối, **đủ 150 câu** | `dev` do model soạn, 150 câu (25 ngoài phạm vi) | đúng 112/125 (89,6%), một phần 8, sai 1, từ chối thừa 4; từ chối đúng 25/25 theo giám khảo (23/25 theo dấu hiệu tự động); faithfulness bám trọn 120/123 (97,6%), không bám 0; ~9,5 s mỗi câu, `--max-tokens 2000` (model suy luận). Một giám khảo; faithfulness chấm bằng đọc các đoạn khớp nhất + `grep`, không đọc đủ (có thể là cận trên) | `6a4afc1`; `bench.answer_eval --max-tokens 2000 --retries 10`; `answers.jsonl` sha256 `635308ce16d5…`, `judge_output_subq.json` `b373ca37b132…`, `faith_output_subq.json` `fe7ba6ebff1f…` (tệp ngoài repo, tạm thời) |
| Câu trả lời LLM ngoài (đo thử, `qwen/qwen3.8-omni-flash:free` qua `api.xkiro.com`, ngoại lệ ADR-004 theo chỉ đạo của chủ repo, chỉ dữ liệu công khai): độ đúng / faithfulness / từ chối | `dev` do model soạn, 50 câu (10 mỗi loại) | đúng 32/40 (80%), một phần 4, sai 2, từ chối thừa 2; từ chối đúng 10/10; faithfulness bám trọn 34/38 (89%), không bám 2/38; ~5–7 s mỗi câu (so với 4B tại chỗ 75% / 81% / 167 s). Chênh lệch chất lượng trong sai số, một giám khảo | `44bd48f`; `bench.answer_eval`; `answers.jsonl` sha256 `b612d4afc1b7…`, `judge_output_qwen38.json` `c18369f6944e…`, `faith_output_qwen38.json` `7bf2980b89c8…` (tệp ngoài repo, tạm thời) |
| Faithfulness câu trả lời LLM (mọi khẳng định thực chất có được 5 đoạn ngữ cảnh hỗ trợ không), chấm bởi một subagent Claude chỉ dựa vào ngữ cảnh | `dev` do model soạn, 36 câu trả lời của `qwen3:4b-instruct` (14 câu từ chối không chấm) | bám trọn **29/36 (81%)**, bám một phần 6/36 (17%), không bám 1/36 (3%). Mẫu nhỏ, một giám khảo; nhiều câu bị cắt ở `num_predict` 200 nên chỉ chấm phần hiển thị | `f745963` (đáp án), ngữ cảnh tính lại bằng cùng cấu hình; `faith_input.json` sha256 `025ab86b4252…`, `faith_output.json` sha256 `36548d14e3ef…` (tệp ngoài repo, tạm thời) |
| Tỉ lệ từ chối đúng (câu không có đáp án) | `dev` do model soạn, mẫu 10 câu `out_of_scope` đầu tiên (trong 25), `qwen3:4b-instruct` tại chỗ, 5 đoạn ngữ cảnh | **10/10** (n nhỏ: khoảng tin cậy rộng, chưa kết luận được tỉ lệ thật) | `f745963`; `bench.answer_eval`; `answers.jsonl` sha256 `f6d3c2502bf6…` (tệp ngoài repo, tạm thời) |
| Độ đúng câu trả lời có trích dẫn, 40 câu trong phạm vi (10 mỗi loại `fact`/`rare_keyword`/`reasoning`/`multi_chunk`, lấy 10 câu đầu mỗi loại), chấm bởi một subagent Claude (không tra lại điều luật, dựa vào đáp án vàng) | `dev` do model soạn, `qwen3:4b-instruct` tại chỗ | đúng 30/40 (75%), một phần 4/40 (10%), sai 2/40 (5%), từ chối thừa 4/40 (10%); trích dẫn hợp lệ ở 78% câu trả lời, 0 trích dẫn sai chỉ số | `f745963`; `bench.answer_eval`; `judge_output_dev.json` sha256 `2fcb4cc0acb8…` (tệp ngoài repo, tạm thời) |

| Toàn bộ chỉ số trên, **chạy một lần** (`2026-12-23`, chủ repo xác nhận) | `held-out` do model soạn (84 câu trong phạm vi + 16 ngoài phạm vi), cấu hình và ngưỡng đã đăng ký ([eval/protocol-v1](./eval/protocol-v1/registered-configs.json)) | **mọi ngưỡng đăng ký đều đạt**: Hit@5 0,964 / MRR@5 0,827 (mặc định), xếp hạng lại 0,885 (ΔMRR +0,058 [+0,017; +0,100]); đúng 74/84 (88,1%), từ chối thừa 2/84, từ chối đúng 15/16 (16/16 theo giám khảo), không bám ngữ cảnh 0/82, trích dẫn hợp lệ 100%. Giới hạn: ngưỡng đặt sau các vòng tinh chỉnh, bộ do model soạn, một giám khảo, bộ sinh ngoài tầng miễn phí | `23ae9e5`; [benchmark](./docs/benchmarks/2026-12-23-held-out.md); Hardware Profile Xeon 2,10 GHz AMX; artifact trong tài liệu (ngoài repo, tạm thời) |

> Số thử đầu tiên (chưa vào Ledger, câu hỏi do model soạn, máy 4 nhân): [docs/benchmarks/2026-12-21-m1-smoke-cpu4.md](./docs/benchmarks/2026-12-21-m1-smoke-cpu4.md).
> Thí nghiệm giảm độ trễ xếp hạng lại (đạt p95 xếp hạng lại 161 ms, tổng mốc A p95 267 ms trên `smoke`, chưa kiểm trên `dev` thật): [docs/benchmarks/2026-12-21-m1-rerank-experiments.md](./docs/benchmarks/2026-12-21-m1-rerank-experiments.md).
> Độ trễ xếp hạng lại theo số ứng viên: [docs/benchmarks/2026-12-21-m1-reranker-latency-cpu4.md](./docs/benchmarks/2026-12-21-m1-reranker-latency-cpu4.md).

### 2.2. Độ trễ (p50 / p95, tính từ lúc máy chủ nhận câu hỏi)

| Mốc / Khâu | Cấu hình | Hardware Profile | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|---|
| Truy xuất trong tiến trình (nhúng câu hỏi + BM25 + vector + RRF; **không** gồm HTTP, không LLM), 125 câu `dev`, một lần chạy (lặp 1) | mặc định, không xếp hạng lại, float32 (`DOCU_DTYPE=auto`) | VM 4 vCPU `Intel Xeon @ 2,80 GHz` (`avx2`/`avx512f`, **không có AMX**), dùng chung, kho 223 đoạn | p50 **376 ms**, p95 **480 ms** (có xếp hạng lại `mMiniLMv2` ở 47% câu: p50 438 ms, p95 1456 ms) | `3f44faa`; `bench.pipeline_eval`; `summary.json` sha256 `e67fe3e0…` (tệp ngoài repo, tạm thời) |
| Mốc A (đoạn trích có dẫn nguồn), qua HTTP, 1 client, **kho 223 đoạn** | cấu hình mặc định trừ `DOCU_TORCH_THREADS=8`, bộ đệm tắt, một lần, 125 yêu cầu | `i7-10700` (8 nhân/16 luồng, AVX2, không AMX), ~23 GiB RAM, WSL2, Docker, `torch` 2.16.0+cpu | p50 **122 ms**, p95 **200 ms**; 7,5 QPS | `0c04770`; [service_load](./docs/benchmarks/artifacts/2026-12-23-i7-10700/service_load_223.json) |
| Truy xuất trong tiến trình, 125 câu `dev` | cấu hình mặc định trừ 8 luồng, float32, một lần | `i7-10700` (8 nhân/16 luồng, AVX2, không AMX), ~23 GiB RAM, WSL2, Docker, `torch` 2.16.0+cpu | p50 **123 ms**, p95 **187 ms** (xếp hạng lại `rerank_n` 10: p95 4418 ms) | `0c04770`; [pipeline_eval](./docs/benchmarks/artifacts/2026-12-23-i7-10700/pipeline_eval.json) |
| Mã hóa câu hỏi | `TBD` | `TBD` | `TBD` | `TBD` |
| BM25 + vector + RRF | `TBD` | `TBD` | `TBD` | `TBD` |
| Xếp hạng lại | `TBD` | `TBD` | `TBD` | `TBD` |
| Mốc B (token đầu tiên của LLM) | `TBD` | `TBD` | `TBD` | `TBD` |
| Sinh câu trả lời không streaming (`qwen3:4b-instruct` qua Ollama, 5 đoạn, `num_predict` 200), 50 câu `dev` | tại chỗ, một lần chạy | VM 4 vCPU `Intel Xeon @ 2,80 GHz` không AMX, dùng chung | trung bình **167 s** mỗi câu (nhỏ nhất ~128 s theo loại, lớn nhất 255 s) | `f745963`; `bench.answer_eval`; cùng `answers.jsonl` |
| Mốc C (câu trả lời ~100 token) | `TBD` | `TBD` | `TBD` | `TBD` |

### 2.3. Tải, bộ đệm và định tuyến

| Chỉ số | Kịch bản | Kết quả thực đo | Git SHA / Artifact |
|---|---|---|---|
| Tỉ lệ trúng bộ đệm | `TBD` | `TBD` | `TBD` |
| Tỉ lệ bộ đệm trả sai | `TBD` | `TBD` | `TBD` |
| Tỉ lệ câu dừng ở mốc A (không gọi LLM) | `TBD` | `TBD` | `TBD` |
| Tỉ lệ dừng sai ở mốc A | `TBD` | `TBD` | `TBD` |
| p95 mốc A ở QPS cao điểm | `TBD` | `TBD` | `TBD` |

## 3. Câu hỏi mở (chặn M1)

Các câu dưới đây chưa có câu trả lời; thiết kế hiện tính cho ba mức giả định (nhỏ / vừa / lớn) ở [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md). Khi chủ repo trả lời, ghi kết quả vào đây kèm ngày và cập nhật PRD/ADR liên quan qua PR.

| # | Câu hỏi | Vì sao quan trọng | Trạng thái |
|---|---|---|---|
| Q1 | **Kích thước kho** (số tài liệu, số trang, số đoạn) | Quyết định cách lưu vector, số mảnh chỉ mục và chi phí nạp | **Giả định thiết kế** (`2026-12-20`): chủ repo chưa có kho tài liệu. Mốc khởi đầu ≤ 10 nghìn tài liệu (~500 nghìn đoạn); mốc mở rộng 1 triệu tài liệu (~50 triệu đoạn). Mức 10 triệu tài liệu nằm ngoài phạm vi cho tới khi có kho thật |
| Q2 | **QPS lúc cao điểm** và số người dùng đồng thời | Quyết định số nhân CPU cho LLM, là khoản chi phí lớn nhất | **Giả định thiết kế** (`2026-12-20`): mốc khởi đầu 5 QPS / 50 người dùng đồng thời; mốc mở rộng 50 QPS / 500 người dùng |
| Q3 | "Dưới 1 giây" là **mốc A, B hay C** | Mốc C không vừa 1 giây trên CPU trừ khi trúng bộ đệm | **Giả định thiết kế** (`2026-12-20`, theo yêu cầu "truy xuất cực nhanh, trả lời chuẩn xác"): cam kết mốc A p95 `< 0,5 s` ở cả hai mốc quy mô; mốc B `< 1 s` ở mốc khởi đầu; mốc C không hứa |
| Q4 | **Loại tài liệu chính** (hợp đồng, báo cáo tài chính, tài liệu kỹ thuật, giáo trình, văn bản pháp luật…) và tỉ lệ bản scan / bảng / biểu đồ | Quyết định bộ phân tích PDF và có cần tìm theo ảnh trang không | **Đã chốt cho M1** (`2026-12-20`): bộ tài liệu M1 là văn bản luật lao động (`45/2019/QH14`, `41/2024/QH15`), PDF có lớp chữ, gần như không bảng/biểu đồ; kho thật vẫn chưa biết |
| Q5 | Điều kiện **"chỉ CPU"** là do chi phí hay do quy định hạ tầng; tài liệu có được gửi ra API ngoài không | Quyết định ADR-004 (LLM tại chỗ hay qua API) | **Đã chốt** (`2026-12-20`): tối ưu chạy trên CPU; tài liệu được gửi qua API Gateway nội bộ cho LLM, xem [ADR-004](./docs/adr/ADR-004-local-retrieval-optional-api-llm.md) |
| Q6 | Ngôn ngữ chính (chỉ tiếng Việt, hay Việt + Anh) | Chọn embedding, reranker và cách tách từ | **Giả định** tiếng Việt là chính, chưa xác nhận |
| Q7 | Giấy phép mã nguồn của repo (các repo CV dùng `MIT`) | Repo **public** từ `2026-12-20` | **Đã chốt** (`2026-12-20`): `MIT`, xem [LICENSE](./LICENSE); giấy phép này không áp dụng cho kho tài liệu, model hay dataset bên ngoài |
| Q8 | **Quyền truy cập và tenant:** người dùng có thấy toàn kho không, hay mỗi người/nhóm chỉ thấy một phần | Lọc quyền sau top-k làm mất kết quả; bộ đệm không theo quyền có thể lộ tài liệu (ADR-005) | **Chưa biết** |
| Q9 | **Máy mục tiêu và ngân sách:** loại máy, giá vCPU, trần chi phí tháng, cloud hay on-prem | M1–M2 phải đo trên đúng máy này | **Đã chốt loại CPU** (`2026-12-23`): CPU x86 phổ thông (AVX2), không yêu cầu AMX; máy đo [`i7-10700`](./docs/benchmarks/2026-12-23-cpu-avx2.md). Ngân sách và nơi chạy: **chưa biết** |
| Q10 | **Có dùng thương mại không** | Một số model ứng viên có giấy phép phi thương mại hoặc chỉ cho nghiên cứu (cần kiểm trên model card: jina-reranker-v2, Vi-Qwen2-RAG, ViRanker, jina-colbert-v2, MinerU, ColEmbed) | **Chưa biết** việc dùng thương mại. Giấy phép các mô hình **đang dùng** đã kiểm trên model card qua API Hugging Face (`2026-12-22`): xem §3.2. Các mô hình ứng viên phi thương mại ở cột trước **không dùng** trong mã. |
| Q11 | Tài liệu có **dữ liệu cá nhân** không; ai làm giao diện | Quy tắc log, lưu trữ, xóa; thiết kế hai nhịp cần giao diện hỗ trợ stream | **Chưa biết** |
| Q12 | Có **đợt dùng thử** để lấy câu hỏi thật không, và giữ nhật ký câu hỏi bao lâu | Cổng `M4` cần lượng câu hỏi thật; tỉ lệ trúng bộ đệm 30% trong R03 chưa có cơ sở (red-team đề nghị lập kế hoạch với 0–10%) | **Một phần** (`2026-12-22`): chưa có đợt dùng thử; để không chặn đo lường, chủ repo chỉ đạo dùng subagent Claude soạn `dev` 150 câu và `held_out` 100 câu cho hai văn bản luật ([ADR-010](./docs/adr/ADR-010-bo-dev-held-out-do-subagent-soan.md), `Accepted` `2026-12-22`, cỡ `held_out` = 100 đã chốt, [eval/](./eval/README.md)). Câu hỏi thật vẫn là mục tiêu |

### 3.1. Giới hạn và rủi ro đã đo (không phải Ledger)

Các điểm dưới đây rút từ [benchmark vòng 18–25](./docs/benchmarks/2026-12-21-scaling.md) trên máy 4 vCPU dùng chung với bộ câu hỏi do model soạn; **không** có số nào vào Ledger (chưa có `dev` set thật, Q9, Q12). Dùng để người duyệt thấy trước các rủi ro vận hành.

| Rủi ro / giới hạn | Mức độ (đo được) | Cách giảm | Tài liệu |
|---|---|---|---|
| 500 nghìn đoạn trên CPU AVX2 (`i7-10700`): **chưa đạt 5 QPS** (một tiến trình 3,2 QPS, p95 451 ms ở 1 client; hai bản sao ~4 QPS, p95 757 ms). 200 nghìn đoạn bão hòa 5,3 QPS (p95 482 ms ở 2 client), gần như không dư địa, chưa đo tải vòng mở | **cao** cho mức khởi đầu thiết kế | `int8` cho bộ nhúng đã thử và chưa đạt tiêu chí; còn vector `float16`, chia mảnh theo tenant, thêm máy (chưa đo ở đây) | [AVX2](./docs/benchmarks/2026-12-23-cpu-avx2.md) |
| Nạp tài liệu thật (Docling) cạnh truy vấn đẩy p99 từ ~0,15 s lên ~0,6 s | vẫn vượt `< 0,5 s` | nạp trên bản sao/vCPU riêng (chưa đo); bộ phân tích `nice 10`, lô nhúng 2, hàng đợi ưu tiên đã bật | scaling, vòng 21 |
| Xếp hạng lại (`bge-reranker-v2-m3`) có lợi ích thống kê (dMRR +0,02…+0,06) nhưng làm thông lượng giảm 3–15 lần và độ trễ truy xuất 0,2–2 s | vượt mốc A | tùy chọn (`DOCU_RERANK=1`, cửa sổ 160, `n=6`); tắt mặc định | [rerank](./docs/benchmarks/2026-12-21-m1-rerank-experiments.md) vòng 23–24 |
| Mô hình 4B tại chỗ: 40–66 s mỗi câu, 10% từ chối thừa ở câu có đoạn vàng, không nhạy với prompt | không dùng được cho mốc A/B | cổng LLM nội bộ (ADR-004); chưa đo | [generation](./docs/benchmarks/2026-12-21-generation-ttft.md) vòng 25 |
| Ảnh container thiếu phông chữ nên phân tích PDF luật (Times New Roman không nhúng) cho 287 khối thay vì 1169, MRR@5 gốc 0,801 so với 0,880 | **đã sửa và xác nhận** (`fonts-liberation`; ảnh dựng lại cho 223 đoạn, MRR@5 0,880/0,698 giống máy phát triển; `docker build` thất bại nếu thiếu phông) | thêm kiểm tra hồi quy phân tích PDF trong CI nếu cần chặt hơn | [service-http](./docs/benchmarks/2026-12-21-service-http.md) vòng 26 |
| Tự rà soát PR #7 (`code-review`, mức medium): các điểm còn lại đã xử lý ở PR sửa lỗi sau rà soát (gateway bắt `https`, tiền kiểm số trang, khôi phục dấu theo tenant, `?wait=true` dùng khóa đọc) | đã sửa | tổng thời gian yêu cầu gateway giờ bị chặn (4× timeout; chậm nhỏ giọt bị cắt) | PR #7, PR sửa lỗi |
| Kiểm lỗ hổng phụ thuộc (`pip-audit` trên `uv export` của `uv.lock`, OSV, `2026-12-22`): 1 lỗ hổng đã biết, `pillow 13.0.0` (`CVE-2026-137940`/GHSA-rr9w-vmjp-9cg9, `ImageMath` chia/lấy dư nguyên có thể gây ngoại lệ phần cứng); chưa có bản vá (13.0.0 là bản mới nhất) | thấp: mã repo và `docling`/`docling-ibm-models` cài trong môi trường đo không gọi `ImageMath` (tìm bằng `grep`); `pillow` chỉ vào qua phụ thuộc của Docling | không đưa ảnh/biểu thức không tin cậy vào `ImageMath`; chạy lại `pip-audit` định kỳ và nâng `pillow` khi có bản vá | OSV |
| AMX **không** còn là yêu cầu (chủ repo, `2026-12-23`). CPU có AMX nhúng nhanh hơn nhiều (đo trên VM khác: 0,2 so với 1,9 s mỗi đoạn) nhưng chỉ là tăng tốc thêm | thông tin | mã tự chọn float32 khi thiếu bf16 gốc (`DOCU_DTYPE`) | [scaling](./docs/benchmarks/2026-12-21-scaling.md) vòng 32, [AVX2](./docs/benchmarks/2026-12-23-cpu-avx2.md) |
| Mọi chất lượng đo trên bộ do model soạn (96 + 96 câu, 2 văn bản luật), cấu hình chọn trên cùng bộ | thiên lệch chọn lọc chưa kiểm chéo độc lập | cần `dev` set thật (Q12), `held-out` chạy đúng một lần cuối M5 | rerank, vòng 16–24 |
| Bộ nhúng `Vietnamese_Embedding`: dữ liệu huấn luyện không công bố, chưa loại trừ rò rỉ | rủi ro đánh giá | `bge-m3` là phương án thay thế thận trọng (chỉ vector: MRR@5 0,747 so với 0,838 trên bộ gốc) | rerank vòng 16 |
| Giấy phép các mô hình đang dùng đã ghi ở §3.2 (Apache-2.0/MIT/CDLA theo model card) | thấp; Q10 (dùng thương mại) vẫn mở | kiểm lại trước khi thương mại hóa | §3.2 |

### 3.2. Giấy phép các mô hình và phụ thuộc đang dùng (kiểm `2026-12-22`)

Đọc từ trường `license` của model card qua `https://huggingface.co/api/models/<id>` (siêu dữ liệu do chủ mô hình tự khai; **không phải tư vấn pháp lý**; cần kiểm lại trước khi thương mại hóa và khi đổi phiên bản).

| Thành phần | Dùng để | Giấy phép (model card) | Ghi chú |
|---|---|---|---|
| `AITeamVN/Vietnamese_Embedding` | nhúng mặc định | Apache-2.0 | dữ liệu huấn luyện không công bố, chưa loại trừ rò rỉ khỏi bộ đánh giá (§3.1) |
| `BAAI/bge-m3` | phương án nhúng thay thế | MIT | |
| `intfloat/multilingual-e5-large` | thử nghiệm nhúng | MIT | |
| `Qwen/Qwen3-Embedding-0.6B` | thử nghiệm nhúng | Apache-2.0 | |
| `BAAI/bge-reranker-v2-m3` | xếp hạng lại tùy chọn | Apache-2.0 | |
| `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` | xếp hạng lại mặc định của mã (tắt) | Apache-2.0 | |
| `docling-project/docling-layout-heron` | bố cục PDF (Docling) | Apache-2.0 | |
| `docling-project/docling-models` | bảng, v.v. (Docling) | `cdla-permissive-2.0` và Apache-2.0 | |
| `Qwen/Qwen3-8B`, `Qwen/Qwen3-4B-Instruct-2507` | LLM tại chỗ chỉ để thử (không dùng sản xuất) | Apache-2.0 | cổng nội bộ (ADR-004) quyết định LLM sản xuất |
| `fonts-liberation` (gói Debian) | phông thay Times New Roman trong ảnh Docker | SIL OFL 1.1 (theo gói Debian) | chưa kiểm lại bằng `dpkg -L`/tệp bản quyền trong ảnh |

## 4. Audit

| Ngày | Phạm vi | Kết quả | Báo cáo |
|---|---|---|---|
| `2026-12-20` | Toàn bộ tài liệu M0: kiểm nguồn (94 dòng), nhất quán (54 vấn đề), phản biện thiết kế CPU, ý tưởng cải tiến (30 ý) | Sửa số sai trong R02/R03, viết lại kiến trúc và giao thức đánh giá, thêm Q8–Q12, ADR-005..009 (Proposed), R04 | [docs/audits/2026-12-20-AUDIT-REPORT.md](./docs/audits/2026-12-20-AUDIT-REPORT.md) |
