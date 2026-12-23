# 04 — Vận hành dịch vụ

Hướng dẫn chạy, cấu hình và theo dõi dịch vụ `docu.serve`. **Máy mục tiêu là CPU phổ thông có AVX2** (không cần AMX); số đo trên loại máy này ở [đo trên AVX2](./benchmarks/2026-12-23-cpu-avx2.md). Trừ khi ghi khác, số liệu dưới đây rút từ [benchmark](./benchmarks/) trên máy 4 vCPU Xeon **có AMX** dùng chung (phần cứng không có AMX chậm hơn nhiều: xem [vòng 32](./benchmarks/2026-12-21-scaling.md)) với bộ câu hỏi do model soạn; **chưa phải số của máy đích** và không nằm trong Ledger của [STATUS.md](../STATUS.md).

## 1. Dựng và chạy ảnh Docker

```bash
docker build -t docu .          # cần BuildKit; sau proxy chặn TLS: docker build --secret id=ca,src=<ca-bundle> -t docu .
docker run -d --name docu -p 8080:8080 \
  -e DOCU_API_KEYS='{"<khóa ≥ 24 ký tự>": {"tenant": "demo", "ingest": true}}' \
  -v docu-data:/data -v docu-hf:/opt/hf docu
```

- Ảnh chạy bằng uid `10001`, dữ liệu ở `/data` (volume), mô hình tải về `/opt/hf` (`HF_HOME`, cũng khai báo `VOLUME`) ở lần chạy đầu (cần mạng tới Hugging Face, hoặc gắn sẵn bộ đệm: `-v <hf-cache>:/opt/hf -e HF_HUB_OFFLINE=1`). Nên gắn volume có tên (`-v docu-hf:/opt/hf`) để không tải lại mô hình mỗi khi tạo container mới; thư mục gắn phải ghi được bởi uid `10001`.
- Phiên bản được ghim: ảnh nền `python:3.12-slim` theo digest (cập nhật: tra lại digest của thẻ, dựng lại, chạy job `image` của CI rồi thay digest trong `Dockerfile`); thư viện Python cài từ `uv.lock` với băm (`uv export --frozen`, cùng khóa với `audit.yml`), `torch`/`torchvision` CPU ghim ở `Dockerfile` và phải đổi theo khi `uv.lock` đổi phiên bản. `.dockerignore` loại `eval/`, `bench/`, `tests/`, `docs/`, `.git`, `.env*`, dữ liệu và khóa khỏi ngữ cảnh build.
- CI chạy `hadolint` (chỉ lỗi mức `error` làm đỏ) và quét ảnh bằng `trivy` ở chế độ chỉ báo cáo (`--exit-code 0 --ignore-unfixed`, mức HIGH/CRITICAL); nâng lên `--exit-code 1` khi nền sạch.
- Ảnh cài `fonts-liberation`: **bắt buộc** cho PDF dùng phông không nhúng (ví dụ Times New Roman trong các văn bản luật); thiếu phông thì phân tích PDF thô hơn và truy xuất kém đi (MRR@5 −0,08, xem [vòng 26](./benchmarks/2026-12-21-service-http.md)). `docker build` thất bại nếu thiếu phông thay thế.
- Một worker duy nhất: mô hình và chỉ mục nằm trong tiến trình. Muốn nhiều hơn thì chạy nhiều bản sao (mỗi bản một chỉ mục riêng) sau bộ cân bằng tải.

## 2. Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DOCU_API_KEYS` | (bắt buộc) | JSON `{khóa: {tenant, groups, ingest}}`; tenant và nhóm lấy từ **khóa**, không từ nội dung yêu cầu. Khóa **≥ 24 ký tự** (trước đây 16); khóa cũ 16–23 ký tự đang chạy: đặt `DOCU_ALLOW_SHORT_KEYS=1` (ghi cảnh báo lúc khởi động, không ghi khóa), rồi đổi khóa và bỏ cờ |
| `DOCU_ALLOW_SHORT_KEYS` | tắt | `1`: chấp nhận khóa 16–23 ký tự trong thời gian đổi khóa |
| `DOCU_DATA_DIR` | `./data` (`/data` trong ảnh) | thư mục chỉ mục (JSON + `.npy`, không pickle) |
| `PORT` | `8080` | cổng nghe |
| `DOCU_EMBED_MODEL` | `AITeamVN/Vietnamese_Embedding` | mô hình nhúng; **đổi mô hình thì phải nạp lại kho** (dịch vụ từ chối khởi động nếu chỉ mục lập bằng mô hình khác) |
| `DOCU_SHARD_BY_TENANT` | tắt | `1`: mỗi tenant một chỉ mục riêng; không đổi chế độ khi thư mục dữ liệu đã có chỉ mục (dịch vụ từ chối khởi động) |
| `DOCU_CACHE_SIZE` | `1024` | bộ đệm kết quả (khóa theo tenant + phạm vi quyền + phiên bản chỉ mục **của tenant đó** (nạp tài liệu ở tenant A không làm mất bộ đệm tenant B; đổi tài liệu hoặc ACL của A vẫn vô hiệu hóa bộ đệm của A, ADR-005 §2); quyền kiểm lại mỗi lần trúng); đặt `0` khi đo tải |
| `DOCU_ANSWER_CACHE_SIZE` | `256` | bộ đệm câu trả lời đã qua kiểm trích dẫn của `POST /v1/answer` và `POST /v1/answer/stream` (dùng chung khóa và mục; trúng thì `/v1/answer/stream` phát lại hai nhịp `sources` rồi `done` từ các trích dẫn đã lưu, không có `token`): lặp lại cùng câu hỏi trong cùng phạm vi quyền và cùng phiên bản chỉ mục thì không gọi LLM. Khóa gồm khóa của bộ đệm truy xuất + mô hình + số đoạn ngữ cảnh; thêm/xóa tài liệu hoặc đổi quyền làm đổi phiên bản chỉ mục nên mục cũ không còn khớp, và mỗi lần trúng kiểm lại mọi tài liệu được trích còn đọc được (ADR-005 §4). Chỉ lưu câu trả lời hợp lệ, không lưu từ chối hay lỗi nhà cung cấp. `0` để tắt; metric `docu_answer_cache_total{result="hit"|"miss"}` |
| `DOCU_LLM_CONCURRENCY` | `8` | số lời gọi LLM tối đa cùng lúc trong một tiến trình; vượt thì `/v1/answer` trả `503` kèm `Retry-After: 1` (luồng stream phát sự kiện `error`), để cổng LLM chậm không làm cạn luồng xử lý và kéo theo `/v1/search`. Câu hỏi **giống hệt đang chạy cùng lúc** dùng chung một lời gọi (chỉ `/v1/answer`, không phải stream). `DOCU_LLM_TIMEOUT` phải trong `(0, 120]` giây (lớn hơn thì dịch vụ không khởi động: bộ truyền tải từ chối giá trị đó), tổng hạn chót mỗi lời gọi là 4× giá trị này |
| `DOCU_SHUTDOWN_WAIT_S` | `25` | khi nhận SIGTERM: ngừng nhận việc nạp mới (`503`), chờ việc đang chạy tối đa chừng này giây, rồi đánh dấu việc chưa xong là `interrupted`. **`docker stop -t` phải lớn hơn** giá trị này cộng ~5 s (uvicorn đóng kết nối trước, tối đa 5 s), ví dụ `-t 40` |
| `DOCU_WAIT_TIMEOUT_S` | `300` | `POST /v1/documents?wait=true` chờ việc nạp tối đa chừng này giây; hết hạn trả `202` kèm `job_id` để poll tiếp |
| `DOCU_INGEST_QUEUE_BYTES` | `157286400` (150 MB) | tổng byte PDF được giữ trong hàng đợi (việc đang chạy không tính); vượt thì `429` + `Retry-After` |
| `DOCU_RATE_LIMIT_RPS` / `DOCU_RATE_LIMIT_BURST` | `10` / `20` | giới hạn theo khóa API, trả `429` + `Retry-After`; `0` để tắt |
| `DOCU_AUTH_FAIL_RPS` / `DOCU_AUTH_FAIL_BURST` | `1` / `10` | giới hạn **thử khóa sai** theo địa chỉ máy khách (xô riêng, tách khỏi giới hạn theo khóa): sau 10 lần `401` liên tiếp nhanh, các yêu cầu sai khóa tiếp theo nhận `429` + `Retry-After`; khóa đúng không bị ảnh hưởng; trần 10 000 địa chỉ trong bộ nhớ; `0` để tắt |
| `DOCU_TRUST_PROXY` | tắt | `1`: lấy địa chỉ máy khách từ phần tử đầu của `X-Forwarded-For` (chỉ bật khi dịch vụ nằm sau proxy tin cậy luôn ghi đè tiêu đề này; nếu không, kẻ tấn công tự đổi địa chỉ để né giới hạn). Tắt: dùng địa chỉ kết nối TCP |
| `DOCU_INGEST_QUEUE_PER_TENANT` | `2` | số việc nạp (đang chờ + đang chạy) tối đa mỗi tenant; vượt thì `429` cho tenant đó, tenant khác vẫn dùng phần hàng đợi toàn cục (4) của mình |
| `DOCU_TORCH_THREADS` | số lõi dùng được (nhỏ hơn của mặt nạ ái lực CPU và hạn mức cgroup `cpu.max`, ví dụ `docker run --cpus=4`) | số luồng PyTorch của luồng suy luận |
| `DOCU_DTYPE` | `auto` | kiểu số của mô hình: `auto` chọn bf16 nếu CPU có `amx_bf16`/`avx512_bf16`, ngược lại float32; `bfloat16`/`float32` để ép (bf16 trên CPU không có bf16 gốc chậm gấp ~25 lần) |
| `DOCU_EMBED_BATCH` | `2` | số đoạn mỗi lô nhúng khi nạp (lô nhỏ chặn thời gian một truy vấn phải chờ) |
| `DOCU_PARSE_NICE` / `DOCU_PARSE_THREADS` / `DOCU_PARSE_CPUS` | `10` / `2` / (tắt) | ưu tiên, số luồng và lõi cho tiến trình phân tích PDF (việc nền) |
| `DOCU_VECTOR_DTYPE` | `float32` | `float16`: lưu vector 16-bit (nửa bộ nhớ vector; chỉ mục lưu trên đĩa theo kiểu đã chọn lúc ghi). Đo trên `dev`: MRR@5 0,848 so với 0,852 (dMRR −0,004 [−0,012; 0,000]), Hit@5 như nhau; xem `docs/benchmarks/2026-12-22-dev-tuning-rounds.md` |
| `DOCU_RERANK` | tắt | `1`: bật xếp hạng lại (xem §5) |
| `DOCU_RERANK_MODEL` / `DOCU_RERANK_WINDOW` / `DOCU_RERANK_N` / `DOCU_RERANK_ALWAYS` / `DOCU_RERANK_PRIOR` | mô hình mặc định của mã / `0` / `6` / tắt / `4` | cấu hình xếp hạng lại |
| `DOCU_ANSWER_CONTEXTS` | `5` | số đoạn đưa vào prompt trả lời |
| `DOCU_METRICS_TOKEN` | (trống) | bật `GET /metrics` (Prometheus) với bearer này; không đặt thì endpoint trả `404`; metrics không chứa nội dung truy vấn |
| `PRIVACY_MODE`, `LLM_GATEWAY_URL`, `LLM_GATEWAY_KEY`, `LLM_MODEL`, `DOCU_LLM_TIMEOUT` | `strict`, —, —, —, `60` | tạo sinh: **tắt** trừ khi `PRIVACY_MODE=gateway`; chỉ đi qua cổng nội bộ (ADR-004); mọi yêu cầu có `Cache-Control: no-store` |
| `DOCU_ALLOW_INSECURE_GATEWAY` | tắt | `1`: cho phép cổng `http://` ngoài loopback (mặc định bắt `https`) |

`OPENBLAS_NUM_THREADS=1` đã đặt sẵn trong ảnh và trong mã: luồng BLAS của `numpy` quay chờ làm nhúng chậm ~3 lần ([vòng 18](./benchmarks/2026-12-21-scaling.md)).

## 3. Nạp và quản lý tài liệu

- `POST /v1/documents` (PDF, khóa có `ingest`): trả `202` kèm `job_id`; một worker, hàng đợi toàn cục bốn việc và trần theo tenant (`DOCU_INGEST_QUEUE_PER_TENANT`), đầy trả `429`. `acl_groups` dạng form tối đa 100 nhóm, mỗi tên ≤ 128 ký tự (như `AclBody`), vượt thì `422`. `?wait=true` đi qua **cùng hàng đợi và giới hạn** (một worker, trần byte), chỉ khác là yêu cầu chờ kết quả tới `DOCU_WAIT_TIMEOUT_S` (hết hạn trả `202` kèm `job_id`; việc bị ngắt trả `503`), nên nhiều lệnh `wait=true` cùng lúc không chiếm thêm CPU/RAM. Nạp lại cùng tệp (cùng nội dung, cùng tenant) thay thế bản cũ; hai lần nạp cùng tệp với nhóm quyền khác nhau là hai việc riêng.
- `GET /v1/jobs/{job_id}` xem trạng thái (chỉ tenant sở hữu). Lỗi chỉ lộ mã `ingest_failed`. Trạng thái việc (id, tenant, `doc_id`, trạng thái, lỗi; **không** có nội dung tài liệu) được ghi nguyên tử vào `jobs.json` trong thư mục dữ liệu và nạp lại khi khởi động, giữ tối đa 200 việc gần nhất. Việc đang `queued`/`running` lúc dịch vụ tắt hoặc chết hiện là `interrupted` với thông điệp "gửi lại tài liệu" (hàng đợi nằm trong bộ nhớ nên không tự chạy lại); client poll thấy trạng thái này thay vì `404` và phải nạp lại tệp. Tắt êm: xem `DOCU_SHUTDOWN_WAIT_S`.
- Nạp một PDF ~90 trang mất ~100 s trên 4 vCPU (Docling) và làm p99 truy vấn tăng lên ~0,6 s trong lúc nạp; nên nạp vào giờ thấp điểm hoặc trên bản sao riêng ([vòng 21](./benchmarks/2026-12-21-scaling.md)).
- `PUT /v1/documents/{doc_id}/acl` đổi nhóm được đọc không cần nạp lại. **ACL rỗng (cả tenant đọc được) phải xin rõ bằng `"tenant_wide": true`** (không kèm nhóm); tên nhóm trống hoặc chứa dấu phẩy bị từ chối `422`, để lỗi gõ không vô tình mở tài liệu. Khi nạp (`POST /v1/documents`), bỏ trống `acl_groups` là mặc định cả tenant, còn giá trị chỉ gồm dấu phẩy/khoảng trắng bị từ chối. `DELETE /v1/documents/{doc_id}` xóa. Dọn vật lý chạy khi rác vượt ngưỡng.
- Giới hạn tải lên: 50 MB mỗi tệp (`DEFAULT_MAX_UPLOAD_BYTES`, **không** cấu hình qua biến môi trường), tối đa 1000 trang (kiểm sơ bộ theo marker `/Type /Page` trước khi chạy Docling, kiểm chính xác sau khi chuyển đổi); tệp không phải PDF hoặc có dấu hiệu mã hóa bị từ chối.

## 4. Sao lưu, nâng cấp, đổi mô hình

- **Sao lưu:** sao chép thư mục dữ liệu khi dịch vụ đang chạy được vì ghi là nguyên tử (vectơ ghi sang tệp mới trước, `meta.json` đổi tên sau cùng); nên dừng dịch vụ hoặc chụp ảnh volume để chắc chắn nhất quán giữa các mảnh.
- **Nâng cấp mã:** dữ liệu cũ vẫn đọc được (tệp `vectors.npy` cũ được nhận khi không có tên trong `meta.json`).
- **Đổi mô hình nhúng:** nạp lại toàn bộ tài liệu vào thư mục dữ liệu mới rồi chuyển; không trộn vectơ của hai mô hình.
- **Đổi chế độ chia mảnh:** như trên, cần thư mục dữ liệu mới.

## 5. Dung lượng và độ trễ (số đo, chưa phải máy đích)

Máy mục tiêu loại AVX2 (`i7-10700`, `DOCU_TORCH_THREADS=8`; dùng các dòng này để tính dung lượng): 223 đoạn 6–7,5 QPS; 200 nghìn đoạn 5,2–5,4 QPS (p95 482 ms ở 2 client); 500 nghìn đoạn 3,1–3,2 QPS (p95 451 ms ở 1 client). Xem [đo trên AVX2](./benchmarks/2026-12-23-cpu-avx2.md). Bảng dưới đo trên **VM Xeon có AMX**, không áp dụng cho máy AVX2.

| Tình huống | Kết quả đo | Nguồn |
|---|---|---|
| 223 đoạn, 1 tiến trình, 4 vCPU | 17–19 QPS, p95 ≤ 0,26 s ở 4 client | [service-http](./benchmarks/2026-12-21-service-http.md) |
| 500 nghìn đoạn, 1 tiến trình | 6,1–6,6 QPS từ 2 client; 4,5 QPS với 1 client (p95 0,29 s) | [scaling](./benchmarks/2026-12-21-scaling.md) |
| 200 nghìn đoạn, 2 bản sao trên cùng 4 vCPU | 12,9 QPS tổng (so với 8,5 QPS một tiến trình) | scaling, vòng 19 |
| 200 nghìn đoạn, 10 tenant, chia mảnh | 13,8 QPS (so với 7,5 QPS chỉ mục phẳng) | scaling, vòng 20 |
| Xếp hạng lại bật (cửa sổ 160) | 2–4 QPS, p95 ~0,6–1,2 s | service-http, vòng 24c |

- **Xếp hạng lại** (`bge-reranker-v2-m3`, `DOCU_RERANK_WINDOW=160`, `DOCU_RERANK_N=6`; vòng 2 trên `dev` cho thấy `DOCU_RERANK_N=10` tốt hơn thêm +0,015 MRR@5 nhưng p95 cao hơn ~1,4 lần). **Cấu hình khuyến nghị trong ngân sách 250 ms (máy có AMX): `DOCU_RERANK=1 DOCU_RERANK_WINDOW=64 DOCU_RERANK_N=4`** (dMRR@5 +0,027 [+0,009; +0,049], p95 bước xếp hạng lại 244 ms; vòng 3 trong [nhật ký tinh chỉnh](./benchmarks/2026-12-22-dev-tuning-rounds.md)) cho cải thiện MRR@5 +0,02…+0,06 có ý nghĩa thống kê nhưng làm chậm 3–15 lần: dùng khi chất lượng quan trọng hơn thông lượng, và dành thêm bản sao.
- **Bộ nhớ (RSS đo được, 1 tiến trình, kho tổng hợp 1024 chiều):** mô hình nhúng `Vietnamese_Embedding` ~1,8 GB (RSS 0,52 → 2,36 GB); sau khi dựng chỉ mục 100 / 200 / 300 / 400 / 500 nghìn đoạn: 3,31 / 4,17 / 5,01 / 5,85 / 6,71 GB (~8,7 KB mỗi đoạn: vectơ float32 4 KB, vùng đệm nhân đôi, văn bản đoạn); sau truy vấn đầu tiên 8,17 GB (BM25 dựng lười thêm ~1,5 GB) với **đỉnh 10,07 GB** trong lúc dựng BM25. Chỉ mục BM25 được dựng ngay lúc khởi động (`warm()`, ~6 s mỗi 200 nghìn đoạn): đỉnh bộ nhớ rơi vào lúc khởi động, không phải ở truy vấn đầu tiên. Tính ~12 KB mỗi đoạn ở trạng thái ổn định và ~15 KB mỗi đoạn ở đỉnh, cộng ~2,4 GB cho mô hình (thêm ~2,3 GB khi xếp hạng lại): 500 nghìn đoạn cần máy ≥ 12 GB RAM trống cho một bản sao; nhân với số bản sao. Số đo từ văn bản tổng hợp trộn từ hai văn bản luật; kho thật có thể khác.

## 6. Theo dõi và sự cố

- `GET /healthz` (sống, luôn trả nhanh vì chạy ngoài hàng đợi luồng), `GET /readyz` (số đoạn, phiên bản chỉ mục, có tạo sinh không; **`503` khi chỉ mục chưa có đoạn nào**). Đặt `DOCU_METRICS_TOKEN` để lấy `/metrics` (có `docu_generation_failures_total{reason="error|rejected"}`).
- Truy vấn **không** được ghi log.
- Không khởi động được: kiểm `DOCU_API_KEYS` hợp lệ; chỉ mục lập bằng mô hình/chế độ chia mảnh khác (thông báo nêu rõ); `LLM_GATEWAY_URL` phải `https` khi bật cổng.
- Truy xuất kém hơn mong đợi trên PDF mới: kiểm số khối do Docling trích (một văn bản ~90 trang nên cho hàng trăm đến hơn nghìn khối); số khối rất thấp thường do thiếu phông hoặc PDF dạng ảnh quét (chưa hỗ trợ OCR).
- Từ chối trả lời (`Tài liệu không có đủ thông tin để trả lời.`) với mô hình nhỏ có thể là từ chối thừa; xem [chất lượng trả lời](./benchmarks/2026-12-21-generation-ttft.md).

## 7. Công cụ đo (thư mục `bench/`)

| Lệnh | Việc |
|---|---|
| `python -m bench.pipeline_eval --pdf-dir … --questions … --out …` | truy xuất đầu cuối (Hit@5/MRR@5, độ trễ, so có và không xếp hạng lại); kiểm độ phủ `gold_spans` trước khi chạy |
| `python -m bench.service_load --url … --key … --questions … --out …` | tải HTTP vòng kín theo số client; ghi QPS, p50/p95, Hit@5/MRR@5 qua HTTP |
| `python -m bench.answer_eval --pdf-dir … --questions … --out … (--ollama-host … ∣ PRIVACY_MODE=gateway)` | sinh câu trả lời có trích dẫn, ghi tỉ lệ từ chối thừa, từ chối đúng với câu ngoài phạm vi, tỉ lệ trích dẫn hợp lệ; ghi `answers.jsonl` (câu hỏi, đáp án vàng, câu trả lời) để người hoặc mô hình chấm được duyệt chấm đúng/sai |
| `python -m docu.eval.dataset … [--policy docs] [--freeze …]` | kiểm và đóng băng bộ câu hỏi (xem [docs/03](./03-EVALUATION-AND-BENCHMARKS.md)) |

Tệp xuất ra phải nằm **ngoài** repo (các lệnh từ chối `--out` trong repo).

## 8. Kiểm lỗ hổng phụ thuộc

`.github/workflows/audit.yml` chạy `pip-audit` (nguồn OSV) trên các gói khóa trong `uv.lock` hằng tuần và khi `uv.lock`/`pyproject.toml` đổi; không thuộc cổng CI bắt buộc vì lỗ hổng mới có thể xuất hiện mà repo không đổi. Chỉ tên gói và phiên bản rời máy chạy. Lỗ hổng đã chấp nhận (hiện chỉ `pillow` 13.0.0, chưa có bản vá) liệt kê ở [STATUS.md](../STATUS.md) §3.1 và được bỏ qua bằng `--ignore-vuln` trong tệp workflow; bỏ khi có bản vá.

> Yêu cầu có `Content-Length` quá lớn bị từ chối `413` trước khi xác thực (1 MB; tải tài liệu: giới hạn tải lên + 1 MB); body chunked không có `Content-Length` phải được reverse proxy giới hạn.
> Khởi động: dịch vụ xóa các tệp `*.tmp` (ở thư mục dữ liệu và một cấp thư mục tenant) mà một lần lưu bị ngắt (OOM-kill, mất điện) để lại, và `fsync` thư mục sau mỗi lần đổi tên tệp lưu để việc đổi tên bền vững khi mất điện.

## 9. Lưu chỉ mục ngoài khóa ghi

`POST/PUT/DELETE` trên `/v1/documents…` chỉ giữ khóa ghi để đổi chỉ mục trong bộ nhớ và **chụp ảnh nhất quán** (`HybridIndex.snapshot`: sao chép danh sách đoạn/tài liệu bất biến và lấy tham chiếu tới vùng đệm vectơ; việc nén chỉ mục là copy-on-write nên tham chiếu không bao giờ bị ghi đè). Khóa được thả rồi mới ghi tệp (`Persister`): một khóa lưu riêng tuần tự hóa các lần ghi, lần lưu cũ bị bỏ nếu đã có bản chụp mới hơn được lưu (gộp), và `ShardedIndex` chỉ ghi lại shard đã đổi (shard chỉ hết "bẩn" sau lần ghi thành công). Ngữ nghĩa không đổi: phản hồi `POST/PUT/DELETE` chỉ trả về sau khi dữ liệu đã nằm trên đĩa, lỗi ghi vẫn thành lỗi `500`; chỉ truy vấn không còn bị chặn.

Số đo (kho tổng hợp 256 chiều, 50 đoạn/tài liệu, một lần đổi ACL; trung vị 5 lần; thời gian giữ khóa ghi = thời gian mọi truy vấn bị chặn):

| Kho | Giữ khóa ghi trước → sau | Thời gian của yêu cầu ghi trước → sau |
|---|---|---|
| 50 nghìn đoạn, 1 shard | 484 ms → 1,2 ms | 484 ms → 372 ms |
| 150 nghìn đoạn, 1 shard | 717 ms → 3,9 ms | 717 ms → 782 ms |
| 50 nghìn đoạn, 2 tenant (80/20) | 282 ms → 0,9 ms | 282 ms → 220 ms |

Độ trễ của chính yêu cầu ghi không giảm (vẫn ghi cả shard bị đổi); lợi ích là truy vấn không còn bị chặn. Phần cải thiện thứ hai (shard sạch không ghi lại) lớn khi có nhiều tenant và thay đổi chỉ chạm tenant nhỏ. Số đo bằng script ngoài repo trên máy phát triển, không phải số của `STATUS.md`.

> **Chế độ chất lượng (tùy chọn, đã đo trên `dev`):** `DOCU_ANSWER_CONTEXTS=8 DOCU_RERANK=1 DOCU_RERANK_WINDOW=160 DOCU_RERANK_N=10` cho `/v1/answer` đúng 119/125 so với 112/125 của mặc định (5 đoạn, không xếp hạng lại) trên `dev`, đổi lại ~60% token đầu vào, một mô hình xếp hạng lại và p95 bước xếp hạng lại ~1,6 s; chưa đạt trọn tiêu chí không-bám-ngữ-cảnh nên chưa là mặc định ([nhật ký](./benchmarks/2026-12-22-dev-tuning-rounds.md)). `DOCU_ANSWER_CONTEXTS` > 5 chỉ có tác dụng từ phiên bản này (trước đó truy xuất trả tối đa 5 đoạn).

> **Bộ điều hợp truy vấn (`DOCU_QUERY_ADAPTER`, tùy chọn, đã đo trên `dev`):** một ma trận `d × d` áp lên vector truy vấn, huấn luyện **theo kho và theo bộ nhúng** từ câu hỏi tổng hợp của chính kho. Đặt đường dẫn tới tệp `.npy`; dịch vụ từ chối khởi động nếu số chiều không khớp bộ nhúng. Cải thiện đo được: Hit@5 0,952 → 0,984, câu trả lời đúng 112 → 116/125 trên `dev`, không thêm lời gọi LLM hay độ trễ lúc phục vụ ([kết quả](./benchmarks/2026-12-22-dev-tuning-rounds.md)). Quy trình (ngoài repo; ma trận là sản phẩm theo kho, không commit): (1) `python -m bench.qbank_eval generate --pdf-dir DIR --out OUT --per-chunk 8 --max-tokens 8000` (cần `PRIVACY_MODE=gateway` và chỉ gửi qua cổng những đoạn được phép rời máy); (2) `python -m bench.adapter_train --pdf-dir DIR --bank OUT/bank.jsonl --out OUT2 --split question`; (3) `DOCU_QUERY_ADAPTER=OUT2/adapter.npy`. Phải huấn luyện lại khi đổi kho hoặc `DOCU_EMBED_MODEL`.

