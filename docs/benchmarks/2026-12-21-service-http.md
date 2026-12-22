# Dịch vụ HTTP đầy đủ trên CPU 4 vCPU — bộ `smoke` (`2026-12-21`)

> **Cập nhật (vòng 16).** Các bảng *bên dưới tiêu đề này* mô tả cấu hình cũ (Qwen3 bỏ dấu + cross-encoder) và đã bị thay thế; số của cấu hình hiện tại ở mục "Cấu hình hiện tại" ngay sau đây.

## Cấu hình hiện tại (`Vietnamese_Embedding`, giữ dấu, lai nghiêng vector, không xếp hạng lại)

Dịch vụ thật (`python -m docu.serve`, `DOCU_CACHE_SIZE=0`, `DOCU_RATE_LIMIT_RPS=0`), nạp hai PDF qua `POST /v1/documents` (bất đồng bộ, 223 đoạn), `bench/service_load.py` vòng kín, 3 vòng mỗi mức (576 yêu cầu). Hai bộ câu hỏi đều do model soạn (gốc, diễn đạt lại); chất lượng qua HTTP **trùng khít** đo offline.

| Client song song | QPS | p50 | p95 | lỗi | Hit@5 / MRR@5 gốc | Hit@5 / MRR@5 diễn đạt lại |
|---|---|---|---|---|---|---|
| 1 | 16–17 | 58–61 ms | 71 ms | 0 | 0,958 / 0,873 | 0,812 / 0,681 |
| 2 | 18 | 108–110 ms | 132–134 ms | 0 | 0,958 / 0,873 | 0,812 / 0,681 |
| 4 | 17–19 | 204–232 ms | 257–269 ms | 0 | 0,958 / 0,873 | 0,812 / 0,681 |
| 8 | 17–19 | 423–473 ms | 485–557 ms | 0 | 0,958 / 0,873 | 0,812 / 0,681 |

Thông lượng bão hòa **~17–19 QPS** (cấu hình cũ: ~5 QPS) và p95 một client `71 ms` (cũ: `274–315 ms`), do bỏ cross-encoder và dùng bộ nhúng nhanh hơn. Mức khởi đầu 5 QPS (Q2) có dư địa ~3,5 lần **chỉ với kho nhỏ này (223 đoạn)**: ở 500 nghìn đoạn thông lượng chỉ ~4,7 QPS (xem [scaling](./2026-12-21-scaling.md)). Đo vòng kín; chưa đo vòng mở và độ trễ đuôi lâu dài. **Lần đo đầu bị `429` ở 137–189/192 yêu cầu** vì giới hạn tốc độ mặc định 10 yêu cầu/giây mỗi khóa (cơ chế đúng): đo năng lực phải đặt `DOCU_RATE_LIMIT_RPS=0`; số Hit@5 của lần đo đó (chỉ dựa trên vài yêu cầu thành công) bị loại. Chỉ mục lưu kèm tên mô hình nhúng và dịch vụ **từ chối nạp** chỉ mục không khớp (đã kiểm: chỉ mục cũ của Qwen bị từ chối với thông báo yêu cầu nạp lại).

---

## Cấu hình cũ (đã thay thế)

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

## Xếp hạng lại qua HTTP (`bge-reranker-v2-m3`, vòng 24c)

Kho 223 đoạn thật (2 tài liệu luật), `Vietnamese_Embedding`, `InferenceThread`, cache và giới hạn tốc độ tắt, 4 vCPU dùng chung, 96 truy vấn mỗi lần đo, `rerank_n=6`, bỏ qua khi hai nhánh đồng ý, 0 lỗi (script `svc_rerank.py` ngoài repo). Bộ gốc ~50% truy vấn được bỏ qua xếp hạng lại; bộ diễn đạt lại không dấu gần như luôn xếp hạng lại.

| Cấu hình | bộ | 1 client | 2 client | 4 client |
|---|---|---|---|---|
| không xếp hạng lại | gốc | 12,1 QPS, p95 105 ms | 12,6 QPS, p95 195 ms | 12,8 QPS, p95 364 ms |
| không xếp hạng lại | diễn đạt lại không dấu | 12,9 QPS, p95 94 ms | 11,7 QPS, p95 200 ms | 12,2 QPS, p95 390 ms |
| cửa sổ 160 | gốc | 3,3 QPS, p95 683 ms | 3,8 QPS, p95 1201 ms | 3,8 QPS, p95 2086 ms |
| cửa sổ 160 | diễn đạt lại không dấu | 2,0 QPS, p95 633 ms | 1,8 QPS, p95 1616 ms | 1,8 QPS, p95 2570 ms |
| cả đoạn | gốc | 1,8 QPS, p95 1335 ms | 1,7 QPS, p95 2883 ms | 1,8 QPS, p95 5358 ms |
| cả đoạn | diễn đạt lại không dấu | 0,8 QPS, p95 1380 ms | — | 0,8 QPS, p95 6654 ms |

- Xếp hạng lại là việc nặng nhất của dịch vụ: thông lượng giảm **3,3–6,5 lần với cửa sổ 160** và **7–15 lần với cả đoạn**; p95 ở 1 client 0,6–0,7 s (cửa sổ) và 1,4 s (cả đoạn). Vượt mốc A (p95 `< 0,5 s`) và mức khởi đầu 5 QPS trên một tiến trình 4 vCPU.
- Hệ quả vận hành: bật xếp hạng lại cần ~3–5 bản sao 4 vCPU cho mỗi 5 QPS (hoặc máy nhiều lõi hơn/phần cứng tăng tốc); nên để tùy chọn theo tenant hoặc cho truy vấn "chất lượng cao" thay vì mặc định. Cửa sổ 160 là cấu hình duy nhất có thể chấp nhận về độ trễ.

## Container thật: cấu hình chạy được nhưng kết quả phân tích PDF khác máy phát triển (vòng 26)

Ảnh `docker build` (từ `Dockerfile`, bản CPU) chạy dưới uid 10001 với `DOCU_SHARD_BY_TENANT=1`, `DOCU_EMBED_BATCH=2`, mô hình lấy từ bộ nhớ đệm HF gắn chỉ đọc: `/healthz` ok, nạp `41-2024-QH15.pdf` qua `POST /v1/documents?wait=true` (Docling thật trong container, 1 phút 44 s), `POST /v1/search` trả đoạn đúng về thai sản; dữ liệu ghi thành `shards.json` + `tenant-<băm>/`. Tức các biến cấu hình mới đi qua được `Dockerfile`.

**Phát hiện:** cùng PDF, cùng phiên bản `docling` (2.159.1), kết quả phân tích **khác** giữa container và môi trường đã dùng để đo benchmark:

| | khối (`Block`) | số từ | số đoạn 512/64 (2 văn bản) | gốc Hit@5 / MRR@5 | diễn đạt lại Hit@5 / MRR@5 |
|---|---|---|---|---|---|
| máy phát triển (venv dùng cho mọi số đo trước) | 1169 (văn bản QH15) | 40 464 | 223 | 0,958 / 0,880 | 0,833 / 0,698 |
| container | 287 (văn bản QH15) | 41 293 | 209 | 0,927 / 0,801 | 0,802 / 0,652 |

- Khối trong container thô hơn (ví dụ tiêu đề, số hiệu và phần mở đầu gộp thành một khối), chia đoạn theo mục kém chính xác nên **truy xuất giảm ~0,08 MRR ở bộ gốc và ~0,05 ở bộ diễn đạt lại** trên cùng 96 + 96 câu. Mọi số benchmark trong repo (vòng 1–25) đo bằng cách phân tích của máy phát triển, nên **chưa phải số của ảnh triển khai**.
- **Nguyên nhân (đã xác định):** ảnh container **không có phông chữ nào** (`fc-list` = 0; máy phát triển có 119). Các PDF luật tham chiếu `Times New Roman` **không nhúng** (`pdffonts`: `emb = no`), nên khi không có phông, trang được dựng thành ảnh cho mô hình bố cục của Docling mất chữ → ít cụm hơn → khối thô hơn (287 so với 1169). Các biến khác đều đã loại trừ bằng thử trực tiếp (vẫn 287 khối): `transformers`/`huggingface-hub`, `pypdfium2`, `pydantic`/`pandas`, bản PyTorch (máy phát triển + torch CPU vẫn 1169), gói `kernels`, bộ đệm mô hình chỉ đọc. Cài `fonts-liberation` (tương thích số đo với Times New Roman) vào container đang chạy cho **1169 khối**, trùng máy phát triển.
- **Sửa:** `Dockerfile` cài `fontconfig fonts-liberation` rồi `fc-cache -f` (giấy phép SIL OFL); kiểm bằng `apt-get install` trong container thật rồi phân tích lại PDF (1169 khối). Ảnh dựng lại chạy ở job `image` của CI. Bài học: ảnh triển khai phải có phông chữ cho PDF không nhúng; PDF có phông nhúng không bị ảnh hưởng.
- Hệ quả: các số benchmark trong repo (đo bằng máy phát triển có phông) là số của ảnh **sau** khi sửa; ảnh trước khi sửa kém ~0,08 MRR. Vẫn nên đo lại trong đúng ảnh triển khai trước khi vào Ledger và thêm kiểm tra hồi quy cho phân tích PDF (đếm khối trên một PDF mẫu).
- **Xác nhận sau khi sửa:** dựng lại ảnh từ `Dockerfile` đã sửa (bước `fc-match "Times New Roman" | grep -qi liberation` chạy trong lúc dựng), phân tích cả hai văn bản trong container rồi truy xuất bằng pipeline mặc định trên 96 + 96 câu: **223 đoạn, gốc Hit@5 / MRR@5 0,958 / 0,880, diễn đạt lại 0,833 / 0,698, giống hệt máy phát triển**. Số đo trong repo vì vậy áp dụng được cho ảnh triển khai (với bộ nhúng và cấu hình như đã nêu).

## Đo trong ảnh container (vòng 27)

Ảnh `docker build` từ `Dockerfile` đã sửa phông, chạy `--network host` (uid 10001), `DOCU_SHARD_BY_TENANT=1`, `DOCU_CACHE_SIZE=0`, `DOCU_RATE_LIMIT_RPS=0`, `Vietnamese_Embedding` từ bộ đệm HF chỉ đọc, 4 vCPU dùng chung. Nạp qua `POST /v1/documents?wait=true`: `41-2024-QH15.pdf` ~100 s, `45-2019-QH14.pdf` 100 s (Docling thật trong container, `nice 10` + 2 luồng). Tải từ máy chủ bằng `bench.service_load` (96 câu mỗi vòng, 2 vòng, 0 lỗi):

| Client | QPS | p50 | p95 | Hit@5 / MRR@5 |
|---|---|---|---|---|
| 1 | 14,9 | 58 ms | 101 ms | 0,958 / 0,871 |
| 2 | 18,2 | 109 ms | 131 ms | 0,958 / 0,871 |
| 4 | 18,7 | 211 ms | 257 ms | 0,958 / 0,871 |

- Số trong container (17–19 QPS bão hòa, p95 ≤ 0,26 s ở 4 client, chất lượng qua HTTP đúng bằng offline: 0,958 / 0,871) **khớp** các số đo ngoài container ở vòng trước (17–19 QPS, p95 71 ms ở 1 client): ảnh không làm chậm dịch vụ đáng kể.
- Giới hạn: kho 223 đoạn, máy dùng chung, bộ câu hỏi do model soạn (nhãn `split` của tệp dùng cho `bench.service_load` là `dev` nhưng không phải `dev` thật); không vào Ledger.
