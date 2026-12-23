# doc-understanding

Hệ **hỏi đáp và đọc hiểu tài liệu tiếng Việt chạy trên CPU, phản hồi dưới 1 giây** ở quy mô lớn: RAG lai (BM25 + vector + xếp hạng lại) làm nền, trả lời hai nhịp (đoạn trích có dẫn nguồn trước, câu trả lời LLM stream sau), mọi việc nặng dồn về lúc nạp tài liệu, và một bộ định tuyến bằng model quyết định để bớt gọi LLM.

> **Trạng thái (`2026-12-23`):** `M1` đang làm. Đã có **dịch vụ truy xuất chạy được trên CPU phổ thông (AVX2)**: tìm lai BM25 + vector + RRF, xếp hạng lại tùy chọn, lọc quyền (ADR-005). Trên `dev` do model soạn: Hit@5 0,952, MRR@5 0,852 ([STATUS.md](./STATUS.md)). Giới hạn đã đo trên `i7-10700`: 200 nghìn đoạn bão hòa ~5 QPS (không dư địa), 500 nghìn đoạn mới 3,2 QPS ([số đo](./docs/benchmarks/2026-12-23-cpu-avx2.md)). Chưa có câu hỏi do người thật viết; chưa chốt kho thật và ngân sách máy.

Repo thuộc nhánh **LLM** ([AI-Engineer-Roadmap](https://github.com/nkthienai-lucky/AI-Engineer-Roadmap), [edge-llm-gateway](https://github.com/nkthienai-lucky/edge-llm-gateway)) và áp dụng cùng bộ quy chuẩn tài liệu + quy trình PR/CI của nhánh **CV** ([AI-Engineer-CV-Roadmap/CONVENTIONS.md](https://github.com/nkthienai-lucky/AI-Engineer-CV-Roadmap/blob/main/CONVENTIONS.md)). Đây là repo **độc lập** với [docs-qa](https://github.com/nkthienai-lucky/docs-qa) (project Giai đoạn 3 của lộ trình LLM); bài học từ `docs-qa` được ghi ở [LESSONS.md §1](./LESSONS.md#1-pre-code-research).

---

## Luồng tổng thể (thiết kế; phần truy xuất đã triển khai, mốc B/C và bộ định tuyến chưa)

```mermaid
flowchart LR
  subgraph Ingest["Nạp tài liệu (offline)"]
    D[PDF / scan] --> P[Phân tích bố cục + OCR]
    P --> K[Chia đoạn + gắn tiêu đề mục]
    K --> I[(Chỉ mục BM25 + vector)]
    P --> F[(Cặp hỏi đáp soạn sẵn)]
  end
  subgraph Ask["Đường hỏi (online)"]
    Q[Câu hỏi] --> C{Bộ đệm /<br/>cặp soạn sẵn}
    C -- trúng --> OUT[Trả lời ngay]
    C -- trượt --> H[Tìm lai + RRF] --> R[Xếp hạng lại 20–30 đoạn]
    R --> A[Mốc A: đoạn trích + trang nguồn<br/>p95 &lt; 0,5 s mục tiêu]
    A --> G{Bộ định tuyến}
    G -- đủ --> DONE[Dừng ở mốc A]
    G -- cần LLM --> L[LLM stream câu trả lời<br/>mốc B / C]
  end
  I --> H
  F --> C
```

Chi tiết và ngân sách thời gian từng khâu: [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md).

## Mục lục tài liệu

| File | Nội dung |
|---|---|
| [STATUS.md](./STATUS.md) | Trạng thái milestone, **Benchmark Ledger** (chỉ số đo thật trên `dev` do model soạn; phần còn thiếu ghi `TBD`) và câu hỏi mở |
| [LESSONS.md](./LESSONS.md) | §1 Pre-Code Research (bẫy đã biết trước khi code) · §2 Post-Execution Incidents (`YYYY-MM-DD [SUCCESS\|WARNING\|FAILURE]`) |
| [CONVENTIONS.md](./CONVENTIONS.md) | Quy chuẩn repo: bộ tài liệu bắt buộc, mã lỗi, log, trung thực số liệu, nhánh/PR/CI/review/merge |
| [AGENTS.md](./AGENTS.md) | Hướng dẫn ngắn cho agent và người mới: cổng kiểm chứng, bố cục repo, luật không tự động hóa được |
| [LICENSE](./LICENSE) | Giấy phép `MIT` cho mã nguồn và tài liệu của repo (không áp dụng cho kho tài liệu, model hay dataset bên ngoài) |
| [docs/01-PRD-AND-SCOPE.md](./docs/01-PRD-AND-SCOPE.md) | Bài toán, Goals/Non-Goals, KPI và milestone `M0–M5` |
| [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md) | Kiến trúc đề xuất: ba mốc A/B/C, ngân sách thời gian, chỉ mục, định tuyến, mở rộng |
| [docs/03-EVALUATION-AND-BENCHMARKS.md](./docs/03-EVALUATION-AND-BENCHMARKS.md) | Giao thức đánh giá đóng băng (dev/held-out), chỉ số chất lượng và độ trễ, quy tắc ghi Ledger |
| [docs/adr/](./docs/adr/) | ADR-001..009: **Accepted** 001, 002, 004, 005, 007, 010; **Rejected** 006 (kênh ngân hàng câu hỏi, không đạt tiêu chí); **Deferred** 003, 008, 009 (và phần còn lại của 006) kèm điều kiện mở lại |
| [docs/m1/](./docs/m1/REUSE-FROM-DOCS-QA.md) | `M1`: phần dùng lại từ docs-qa, harness đo mốc gốc, bộ tài liệu và bộ câu hỏi đề xuất |
| [docs/research/](./docs/research/) | R01..R03: ba bản nghiên cứu nền ngày `2026-12-20`; R04: ý tưởng cải tiến xếp hạng theo bằng chứng |
| [docs/audits/](./docs/audits/) | Báo cáo audit toàn bộ tài liệu (lần 1: `2026-12-20`) và bốn báo cáo gốc |

## Kiểm tra trước khi đẩy PR

`./ops/verify.sh` chạy docs gate (`ops/check_docs.py`: link/anchor, secrets, conflict marker), `ruff format --check`, `ruff check`, `mypy --strict` và `pytest`. CI chạy đúng lệnh này (`uv sync --extra dev`).

```bash
./ops/verify.sh
```

Từ `M1` có mã Python (`src/docu/`, `bench/`); CI chạy thêm `pytest` (cài bằng `uv sync --extra test`). `ruff` và `mypy --strict` thêm sau (xem [CONVENTIONS.md §5](./CONVENTIONS.md#5-quy-trình-pull-request-cicd-code-review--merge)).

## Chạy dịch vụ

Cần Python 3.12, các extra `service`, `models`, `parse` và `torch` bản CPU. Một worker duy nhất (model và chỉ mục nằm trong tiến trình): trên `i7-10700` (AVX2, `DOCU_TORCH_THREADS=8`) ~7 QPS với kho 223 đoạn, ~5 QPS ở 200 nghìn đoạn, ~3 QPS ở 500 nghìn đoạn; muốn hơn thì chạy nhiều bản sao sau bộ cân bằng tải hoặc bật `DOCU_SHARD_BY_TENANT=1`. Hướng dẫn vận hành đầy đủ ở [docs/04-VAN-HANH.md](./docs/04-VAN-HANH.md); số đo ở [đo trên AVX2](./docs/benchmarks/2026-12-23-cpu-avx2.md) và [scaling](./docs/benchmarks/2026-12-21-scaling.md).

```bash
export DOCU_API_KEYS='{"<khóa ≥ 16 ký tự>": {"tenant": "demo", "groups": [], "ingest": true}}'
export DOCU_DATA_DIR=./data        # chỉ mục lưu ở đây (JSON + .npy, không pickle)
python -m docu.serve               # cổng 8080 (PORT)
```

| Endpoint | Việc |
|---|---|
| `GET /healthz`, `GET /readyz` | sống / sẵn sàng (số đoạn, phiên bản chỉ mục) |
| `POST /v1/search` `{"query": "..."}` | đoạn trích có trang nguồn; tenant và nhóm lấy từ **khóa API**, không từ nội dung yêu cầu |
| `POST /v1/documents` (PDF) | nạp tài liệu (`acl_groups` tùy chọn; cần khóa có `ingest`). **Trả `202` kèm `job_id`** (hàng đợi nền, một worker); `?wait=true` để chờ đồng bộ. `doc_id` gồm cả tenant nên hai tenant tải cùng một tệp không đụng nhau |
| `GET /v1/jobs/{job_id}` | trạng thái `queued/running/done/failed` (chỉ tenant sở hữu thấy; lỗi chỉ có mã `ingest_failed`) |
| `PUT /v1/documents/{doc_id}/acl` | đổi nhóm được đọc, không cần nạp lại |
| `DELETE /v1/documents/{doc_id}` | xóa tài liệu của tenant |
| `POST /v1/answer`, `POST /v1/answer/stream` (SSE: `sources` → `token`… → `done`) | câu trả lời có trích dẫn `[N]`, từ chối khi không đủ thông tin; **tắt** trừ khi `PRIVACY_MODE=gateway` và đặt `LLM_GATEWAY_URL`, `LLM_GATEWAY_KEY`, `LLM_MODEL` (ADR-004) |

Biến khác: `DOCU_CACHE_SIZE` (mặc định 1024; đặt 0 khi đo tải), `DOCU_TORCH_THREADS`, `DOCU_RATE_LIMIT_RPS` / `DOCU_RATE_LIMIT_BURST` (mỗi khóa API, mặc định 10 / 20, trả `429` + `Retry-After`; 0 để tắt), `DOCU_EMBED_MODEL` (mặc định `AITeamVN/Vietnamese_Embedding`; phải nhúng lại kho khi đổi), `DOCU_ALLOW_INSECURE_GATEWAY=1` (cho phép `LLM_GATEWAY_URL` dạng `http://` ngoài loopback; mặc định bắt `https`), `DOCU_EMBED_BATCH` (số đoạn mỗi lô nhúng khi nạp, mặc định 2: lô nhỏ chặn thời gian một truy vấn phải chờ), `DOCU_RERANK=1` (bật cross-encoder, tắt mặc định vì làm chậm 10–20 lần; với `DOCU_RERANK_MODEL=BAAI/bge-reranker-v2-m3` đo được dMRR +0,02…+0,05 có ý nghĩa thống kê, xem vòng 23; kèm `DOCU_RERANK_WINDOW=160` chỉ chấm cửa sổ tốt nhất của mỗi đoạn: nhanh hơn ~2,3 lần với chất lượng không phân biệt được, vòng 24; `DOCU_RERANK_N` mặc định 6, `DOCU_RERANK_ALWAYS=1`, `DOCU_RERANK_PRIOR` mặc định 4), `DOCU_ANSWER_CONTEXTS` (số đoạn đưa vào prompt, mặc định 5), `DOCU_LLM_TIMEOUT` (giây, tối đa 120), `DOCU_METRICS_TOKEN` (bật `GET /metrics` dạng Prometheus, cần bearer token này; không đặt thì endpoint trả 404; metrics không chứa nội dung truy vấn). Câu hỏi gõ không dấu được khôi phục dấu từ thống kê kho trước khi nhúng (`docu.accents`). Truy vấn không được ghi log. `Dockerfile` (CPU) đã build và chạy thử; sau proxy chặn TLS dùng `docker build --secret id=ca,src=<ca-bundle> .`. Chi tiết kiểm chứng: [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md).

- `DOCU_SHARD_BY_TENANT=1`: mỗi tenant một chỉ mục riêng (truy vấn chỉ quét kho của tenant mình; đo ở 200 nghìn đoạn/10 tenant: 7,5 → 13,8 QPS, xem [scaling](docs/benchmarks/2026-12-21-scaling.md)). Không đổi chế độ khi thư mục dữ liệu đã có chỉ mục.
