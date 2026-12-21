# LESSONS — Kinh nghiệm Kỹ thuật & Nhật ký Sự cố (`doc-understanding`)

> **Quy tắc tách bạch:** Mục 1 (**Pre-Code Research**) ghi các bẫy kỹ thuật đã biết **trước khi viết code**, rút từ ba bản nghiên cứu [R01–R03](./docs/research/) và từ repo tiền nhiệm [docs-qa](https://github.com/nkthienai-lucky/docs-qa). Mục 2 (**Post-Execution Incidents**) chỉ ghi sự cố thực sự xảy ra khi chạy code/benchmark của repo này, theo định dạng `YYYY-MM-DD [SUCCESS|WARNING|FAILURE]` với ba ý: **What happened / Why / Next time**.

---

## 1. Pre-Code Research

### `[R03]` — LLM là khâu duy nhất không vừa 1 giây trên CPU
- **Phát hiện:** phần tìm kiếm + xếp hạng lại đến mốc A ước khoảng `250–350 ms` p95 (chưa gồm fan-out và hàng đợi); còn LLM đọc prompt `~1.000` token với model `1,7B` mất khoảng `4 s` trên 4 vCPU (tự đo ngoài repo), và viết `100` token mất `1,5–3,5 s`. Thêm nhân giúp bước đọc prompt nhưng tốc độ viết gần như dừng tăng sau `~16` luồng.
- **Thiết kế phòng ngừa:** trả lời hai nhịp (mốc A trước, LLM stream sau), bộ đệm + cặp hỏi đáp soạn sẵn, bộ định tuyến bỏ bớt lời gọi LLM. Không hứa mốc C dưới 1 giây. Xem [ADR-002](./docs/adr/ADR-002-heavy-work-at-ingest-time-two-beat-response.md).

### `[R03]` — Xếp hạng lại là nút thắt lớn nhất của phần tìm kiếm
- **Phát hiện:** reranker cỡ `bge-reranker-v2-m3` tự đo `~1,67 s` cho `20` đoạn × `256` token int8 trên 4 vCPU (đồ thị ONNX tự dựng, chưa tối ưu, mức bi quan).
- **Thiết kế phòng ngừa:** giới hạn `20–30` đoạn, cắt còn `~192` token mỗi đoạn, int8 bắt buộc, LambdaMART lọc ứng viên trước, đo reranker trên đúng máy sẽ thuê ở `M2`.

### `[R02]` — Luôn giữ tìm theo từ khóa bên cạnh vector
- **Phát hiện:** LIMIT (ICLR 2026) chứng minh số chiều vector giới hạn tập tài liệu có thể trả về; embedding hàng đầu đạt dưới `20%` recall@100 trên bộ LIMIT, BM25 gần như hoàn hảo. ViDoRe V3 cho thấy bước xếp hạng lại cộng `~13` điểm nDCG@10.
- **Thiết kế phòng ngừa:** chỉ mục lai BM25 + vector + RRF + xếp hạng lại là baseline bắt buộc, không thử nghiệm "chỉ vector".

### `[R02 + R03]` — Số tiếng Việt phần lớn chưa được kiểm chứng
- **Phát hiện:** chưa benchmark công khai nào có PDF tiếng Việt; điểm của `Vietnamese_Embedding` mạnh ở văn bản pháp luật (tự công bố) nhưng thấp hơn `bge-m3` trên VN-MTEB (đo độc lập). PaddleOCR-VL-1.8 có tiếng Việt trong MDPBench (88,15, sửa sau audit); mức hỗ trợ tiếng Việt của Qwen3 và XProvence chưa kiểm được.
- **Thiết kế phòng ngừa:** mọi lựa chọn model phải so trên bộ đánh giá riêng ở [docs/03](./docs/03-EVALUATION-AND-BENCHMARKS.md), không chọn theo bảng xếp hạng.

### `[R02]` — Nén ngữ cảnh và số tự công bố có thể sai lệch
- **Phát hiện:** một nghiên cứu 6/2026 thấy `35,7%` câu đúng thành sai sau khi nén ngữ cảnh; con số `40,6` của ReasonRank chỉ ở một cấu hình đặc biệt (bảng chính `38,03`, tái lập `38,0`); `98,7%` của PageIndex chưa ai tái lập; số `0,11 s` của thử nghiệm bộ đệm AWS chỉ là một câu ví dụ, trung bình thật là `1,84 s` và khoảng 7% câu trúng bộ đệm bị trả sai (sửa sau audit).
- **Thiết kế phòng ngừa:** mọi bộ nén / reranker / agent mới phải đo lại trên `dev` trước khi bật mặc định; ghi rõ nguồn "tự công bố" hay "đo độc lập" trong tài liệu.

### `[R03]` — Không dựng trên IPEX / IPEX-LLM
- **Phát hiện:** Intel ngừng hỗ trợ IPEX từ cuối 3/2026 và lưu trữ IPEX-LLM ngày 28/1/2026.
- **Thiết kế phòng ngừa:** chỉ dùng runtime còn bảo trì: llama.cpp, OpenVINO GenAI, vLLM CPU, SGLang CPU, ONNX Runtime.

### `[docs-qa]` — Giao thức đánh giá phải đóng băng trước khi tinh chỉnh
- **Phát hiện:** README của `docs-qa` ghi lại rằng lần chạy held-out bị gián đoạn rồi chạy lại toàn bộ, nên không còn là lần chạy held-out đầu tiên "sạch"; các số được ghi lại cũng có trước những thay đổi pipeline về sau và không được chạy lại.
- **Thiết kế phòng ngừa:** kế thừa quy tắc của `docs-qa`: tinh chỉnh chỉ trên `dev`, tối đa ba vòng, các cấu hình so sánh dùng chung `top_k` cuối và prompt hash, `held-out` chạy **một lần** ở cuối; mọi thay đổi pipeline sau một lần đo phải ghi rõ số cũ là "baseline lịch sử".

### `[docs-qa]` — Không gửi trích đoạn kho tài liệu sang bên thứ ba khi chưa xác nhận điều khoản
- **Phát hiện:** `docs-qa` đặt quy tắc không gửi corpus excerpts sang gateway bên ngoài cho tới khi giấy phép kho và điều khoản lưu trữ của nhà cung cấp được xác nhận.
- **Thiết kế phòng ngừa:** mọi lời gọi ra ngoài (LLM, Gemini Decision…) phải qua cờ `PRIVACY_MODE` (`strict` mặc định khi chưa cấu hình gateway, `gateway` khi gửi qua API Gateway nội bộ); xem [ADR-004](./docs/adr/ADR-004-local-retrieval-optional-api-llm.md) và [CONVENTIONS.md §4](./CONVENTIONS.md#4-kỷ-luật-git-bản-quyền--trung-thực-số-liệu).

### `[AUDIT 2026-12-20]` — Ngân sách thiết kế từng lạc quan một chiều
- **Phát hiện:** audit bốn hướng (kiểm nguồn, nhất quán, red-team, ý tưởng) thấy các con số của bản M0 cùng lệch về phía lạc quan: tổng mốc A ghi `300–350 ms` nhưng các dòng cộng lại `252–352 ms` và chưa tính fan-out/hàng đợi; LLM `1,7B` tốn khoảng `27` giây-nhân mỗi câu theo chính số tự đo chứ không phải `10–25`; BM25 âm tiết tăng chi phí theo cỡ kho; lọc quyền đặt sau top-k và bộ đệm không theo quyền là lỗi đúng/sai và bảo mật, không chỉ là lỗi tốc độ.
- **Thiết kế phòng ngừa:** mọi số trong tài liệu thiết kế ghi rõ loại bằng chứng; tổng ngân sách phải được tính lại từ các dòng; mỗi tài liệu thiết kế lớn qua một lượt audit độc lập trước khi chuyển ADR sang `Accepted`. Báo cáo: [docs/audits/2026-12-20-AUDIT-REPORT.md](./docs/audits/2026-12-20-AUDIT-REPORT.md).

---

## 2. Post-Execution Incidents (Từ `M1` trở đi)

- `2026-12-20 [WARNING]` **Bộ câu hỏi M1 do model soạn.** What happened: chủ repo không có người viết câu hỏi và yêu cầu model tự soạn; 112 câu (`eval/smoke/questions.jsonl`) do các subagent soạn từ hai luật, `gold_span` đã kiểm khớp nguyên văn bằng script. Why: trái quy tắc [docs/03 §2](./docs/03-EVALUATION-AND-BENCHMARKS.md#2-các-tập-dữ-liệu) (`dev`/`held-out` phải là câu thật, viết tay); đáp án đúng nghĩa chưa có người kiểm, câu hỏi có thể dễ hơn câu người dùng thật (ví dụ ít lỗi chính tả, ít câu mơ hồ). Next time: số đo trên bộ này vào Ledger phải ghi rõ "câu do model soạn"; không dùng làm cơ sở cho `held-out`; thay bằng câu thật ngay khi có người viết hoặc nhật ký câu hỏi (Q12).
- `2026-12-21 [FAILURE]` **Lần đo smoke đầu bị sai vì `gold_span` không khớp đoạn Docling.** What happened: Hit@5 `v2b_norerank` = 0,354 (lần chạy `2026-12-20`); chỉ 48/125 span tồn tại trong đoạn Docling. Why: `gold_spans` lấy từ `pdftotext`, còn Docling bỏ ký hiệu mục (`2.`, `a)`) nên span không bao giờ là chuỗi con của đoạn; tôi đã phát hiện nghi vấn nhưng vẫn commit số đo trước khi kiểm. Next time: trước mọi lần đo, chạy kiểm "span có mặt trong đoạn" (trần độ phủ) và chặn đo nếu dưới 100%; không commit số đo khi chưa kiểm trần. Sau sửa: 125/125, Hit@5 `v2b_norerank` = 0,854.
- `2026-12-21 [SUCCESS]` **Giảm độ trễ xếp hạng lại từ ~48 s xuống ~160 ms trên 4 vCPU (bộ `smoke`).** What happened: thay `bge-reranker-v2-m3` fp32/50 ứng viên bằng `mmarco-mMiniLMv2` bf16/AMX/6 ứng viên và nhúng ngay trong tiến trình; độ chính xác không giảm (Hit@5 0,885, MRR@5 0,781). Why: chi phí cross-encoder tỉ lệ với số ứng viên và độ dài; bf16 trên AMX nhanh ~4 lần fp32; Ollama chạy chung 4 nhân làm chậm bước xếp hạng lại ~2 lần. Next time: đo từng bước **trong pipeline đầy đủ**, không chỉ đo rời (đo rời cho 176 ms, trong pipeline 303 ms); cắt `max_length` xuống 256 và int8 động của `torch` đều làm xấu đi; cấu hình chọn trên `smoke` phải xác nhận lại trên `dev` thật.
- `2026-12-21 [WARNING]` **Pilot ADR-006 (Qwen3-1.7B cục bộ) không cải thiện truy xuất.** What happened: 292 câu hỏi sinh phủ 138/223 đoạn; mở rộng BM25 trung tính (dMRR +0,006, CI chứa 0), kênh ngân hàng câu hỏi giảm MRR@5 0,22–0,26. Why: câu hỏi quá chung, phủ 62% đoạn, model nhỏ viết bằng chứng không nguyên văn nên bị loại nhiều; lọc theo điểm không loại được câu chung. Next time: trước khi sinh hàng loạt, thử 20 đoạn và đọc câu thật; thêm bộ lọc đặc thù (một câu chỉ nên khớp ít đoạn); thử model lớn hơn qua gateway; không đưa câu sinh vào kênh tìm kiếm riêng khi chưa đo trên `dev` thật.
- `2026-12-21 [WARNING]` **`post_json` chép từ docs-qa thiếu `Cache-Control: no-store`**, trái ADR-004 và AGENTS.md; mọi lời gọi tới gateway sẽ có thể bị cache L1/L2 không khóa theo quyền. Đã sửa kèm test; chưa có gateway thật nên chưa kiểm hành vi phía gateway.
- `2026-12-21 [WARNING]` **Pilot ADR-006 lần 2 (644 câu do Claude soạn): không lợi ích có ý nghĩa; hai bộ lọc làm hại.** What happened: câu đặc thù đưa hiệu ứng của kênh ngân hàng/mở rộng BM25 từ âm (1,7B) về ~0/dương nhẹ, mọi CI chứa 0; lọc điểm thấp và lọc khứ hồi giảm MRR@5 ~0,10 (CI âm). Qwen3-4B cục bộ mất ~56 s/đoạn (~3 giờ) nên bị dừng. Why: bộ lọc loại câu của các đoạn khó nên phủ kho lệch; câu sinh và câu đánh giá cùng họ model. Next time: ước tính thời gian sinh trên 5 đoạn trước khi hứa với chủ repo (tôi báo "3 giờ" sau khi đã chạy); lọc theo độ phủ từng đoạn (giữ ít nhất k câu mỗi đoạn) thay vì cắt theo điểm toàn cục; không dùng `qwen3:4b` thường cho sinh JSON (suy luận lẫn vào đầu ra).


- `2026-12-21 [SUCCESS]` **Bộ lọc theo độ phủ (`filter_per_chunk`) loại bỏ tác hại của lọc toàn cục nhưng không thêm lợi ích; kênh ngân hàng nhúng câu hỏi hai lần.** What happened: giữ ≥ 2 câu/đoạn cho MRR@5 trung tính (dMRR −0,001 / +0,006, CI chứa 0), giữ 1 câu/đoạn hại (−0,084). Kênh ngân hàng thêm ~+210 ms vì nhúng câu hỏi hai lần (khóa nhớ dùng câu gốc, còn truy xuất vector nhúng câu đã bỏ dấu); sửa còn ~+100 ms. Why: độ dư thừa câu hỏi mỗi đoạn quan trọng hơn chất lượng từng câu; khóa nhớ phải dùng cùng dạng chuẩn hóa với nơi tiêu thụ. Next time: khi một chi phí "lạ" xuất hiện, in thử số lần gọi hàm đắt trước khi suy đoán nguyên nhân (suy đoán đầu tôi — vòng lặp Python — sai).
- `2026-12-21 [SUCCESS]` **Dịch vụ HTTP: luồng suy luận chuyên dụng giảm p50 từ 369 xuống 236 ms; bộ đệm làm số tải sai.** What happened: suy luận chạy trong luồng thread pool của FastAPI chậm ~1,5 lần so với đo offline; chuyển sang một `ThreadPoolExecutor(1)` đặt `torch.set_num_threads` trong luồng đó thì khớp đo offline (p95 274 ms). Lần đo tải đầu cho 460–520 QPS vì mọi truy vấn trúng bộ đệm. Why: PyTorch/OpenMP chậm ở luồng ngắn hạn; truy vấn lặp trúng bộ đệm. Next time: đo từng đường chạy thật (HTTP) song song với đo offline và so khớp, tắt bộ đệm khi đo tải, và nghi ngờ mọi QPS cao bất thường.
- `2026-12-21 [WARNING]` **`percentile(values, q)` của harness nhận `q` trong 0..100;** tôi truyền `0.95` trong `bench/pipeline_eval.py` nên "p95" thực chất là giá trị nhỏ nhất. Test đơn vị bắt được (p95 < p50). Đã sửa. Next time: đặt tên/đơn vị rõ ở chữ ký hàm và luôn có test p95 ≥ p50.
- `2026-12-21 [WARNING]` **Đẩy hai commit khi cổng `verify.sh` còn đỏ.** What happened: khi thêm test `/metrics`, cổng tài liệu bắt hai chuỗi giống "secret" (`secret = "..."`, token giả) nhưng tôi chạy `./ops/verify.sh | tail -1; git commit ... && git push`, nên mã thoát của cổng bị `tail` che và hai commit lỗi được đẩy lên nhánh PR (sửa ở commit sau). Why: pipe vào `tail` trả mã thoát của `tail`, và `;` bỏ qua thất bại. Next time: chạy `./ops/verify.sh > log 2>&1 && git commit ... && git push` (không pipe), và đặt tên biến test không giống bí mật (`needle`, không `secret`/`token`).
- `2026-12-21 [FAILURE]` **CI đỏ vì extra `dev` thiếu `uvicorn`, máy local không thấy.** What happened: `mypy --strict` trong CI báo `uvicorn` không tìm thấy (`src/docu/serve.py`) ở commit `ca4e580`; local pass vì venv có sẵn gói. Why: tôi chỉ chạy `verify.sh` trong môi trường đã cài dư gói, không chạy trong môi trường sạch như CI. Next time: sau khi thêm một import mới (đặc biệt module chỉ có ở extra), chạy mô phỏng CI trong worktree sạch (`uv sync --extra dev` + `uv run ./ops/verify.sh`); kiểm trạng thái CI trên PR (`gh api .../actions/runs`) sau mỗi vài commit thay vì cuối cùng. Job `image` (build Docker + `/healthz`) chạy xanh trên GitHub ngay lần đầu.
- `2026-12-21 [SUCCESS]` **Hợp nhất điểm reranker với vị trí RRF tăng MRR@5 từ 0,775 lên 0,826 (+0,05) và còn +0,033 sau kiểm định chéo.** What happened: tổng điểm `z(rerank) − w·rank_RRF` với `w=2`, 8 ứng viên thắng rõ so với sắp xếp thuần theo reranker (reranker nhỏ đôi khi đẩy đoạn đúng xuống). Why: RRF mang tín hiệu bổ sung (khớp từ + ngữ nghĩa) mà reranker bf16 nhỏ không có. Next time: khi chọn tham số trên bộ nhỏ, luôn chạy kiểm định chéo để ước lượng độ lệch chọn lọc (ở đây giảm lợi ích từ +0,05 xuống +0,033) trước khi tin; cache điểm model một lần rồi mô phỏng biến thể offline rẻ hơn rất nhiều so với chạy lại pipeline.

