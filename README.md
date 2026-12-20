# doc-understanding

Hệ **hỏi đáp và đọc hiểu tài liệu tiếng Việt chạy trên CPU, phản hồi dưới 1 giây** ở quy mô lớn: RAG lai (BM25 + vector + xếp hạng lại) làm nền, trả lời hai nhịp (đoạn trích có dẫn nguồn trước, câu trả lời LLM stream sau), mọi việc nặng dồn về lúc nạp tài liệu, và một bộ định tuyến bằng model quyết định để bớt gọi LLM.

> **Trạng thái:** `M0 — Khởi tạo tài liệu nền` (chưa có code ứng dụng). Mọi số đo trong [STATUS.md](./STATUS.md) đang là `TBD`. Thiết kế hiện tại dựa trên ba bản nghiên cứu ngày `2026-12-20` trong [docs/research/](./docs/research/) và còn chờ chốt quy mô kho, QPS cao điểm và loại tài liệu (xem [STATUS.md §3](./STATUS.md#3-câu-hỏi-mở-chặn-m1)).

Repo thuộc nhánh **LLM** ([AI-Engineer-Roadmap](https://github.com/nkthienai-lucky/AI-Engineer-Roadmap), [edge-llm-gateway](https://github.com/nkthienai-lucky/edge-llm-gateway)) và áp dụng cùng bộ quy chuẩn tài liệu + quy trình PR/CI của nhánh **CV** ([AI-Engineer-CV-Roadmap/CONVENTIONS.md](https://github.com/nkthienai-lucky/AI-Engineer-CV-Roadmap/blob/main/CONVENTIONS.md)). Đây là repo **độc lập** với [docs-qa](https://github.com/nkthienai-lucky/docs-qa) (project Giai đoạn 3 của lộ trình LLM); bài học từ `docs-qa` được ghi ở [LESSONS.md §1](./LESSONS.md#1-pre-code-research).

---

## Luồng tổng thể (thiết kế, chưa triển khai)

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
| [STATUS.md](./STATUS.md) | Trạng thái milestone, **Benchmark Ledger** (chỉ số đo thật, hiện toàn `TBD`) và câu hỏi mở |
| [LESSONS.md](./LESSONS.md) | §1 Pre-Code Research (bẫy đã biết trước khi code) · §2 Post-Execution Incidents (`YYYY-MM-DD [SUCCESS\|WARNING\|FAILURE]`) |
| [CONVENTIONS.md](./CONVENTIONS.md) | Quy chuẩn repo: bộ tài liệu bắt buộc, mã lỗi, log, trung thực số liệu, nhánh/PR/CI/review/merge |
| [AGENTS.md](./AGENTS.md) | Hướng dẫn ngắn cho agent và người mới: cổng kiểm chứng, bố cục repo, luật không tự động hóa được |
| [LICENSE](./LICENSE) | Giấy phép `MIT` cho mã nguồn và tài liệu của repo (không áp dụng cho kho tài liệu, model hay dataset bên ngoài) |
| [docs/01-PRD-AND-SCOPE.md](./docs/01-PRD-AND-SCOPE.md) | Bài toán, Goals/Non-Goals, KPI và milestone `M0–M5` |
| [docs/02-ARCHITECTURE.md](./docs/02-ARCHITECTURE.md) | Kiến trúc đề xuất: ba mốc A/B/C, ngân sách thời gian, chỉ mục, định tuyến, mở rộng |
| [docs/03-EVALUATION-AND-BENCHMARKS.md](./docs/03-EVALUATION-AND-BENCHMARKS.md) | Giao thức đánh giá đóng băng (dev/held-out), chỉ số chất lượng và độ trễ, quy tắc ghi Ledger |
| [docs/adr/](./docs/adr/) | ADR-001..009: **Accepted** 001, 002, 004, 005, 007; **Proposed** 003, 006, 008, 009 (chờ số đo ở M1–M3) |
| [docs/m1/](./docs/m1/REUSE-FROM-DOCS-QA.md) | `M1`: phần dùng lại từ docs-qa, harness đo mốc gốc, bộ tài liệu và bộ câu hỏi đề xuất |
| [docs/research/](./docs/research/) | R01..R03: ba bản nghiên cứu nền ngày `2026-12-20`; R04: ý tưởng cải tiến xếp hạng theo bằng chứng |
| [docs/audits/](./docs/audits/) | Báo cáo audit toàn bộ tài liệu (lần 1: `2026-12-20`) và bốn báo cáo gốc |

## Kiểm tra trước khi đẩy PR

`./ops/verify.sh` chạy `ops/check_docs.py` (thuần stdlib, cần `python3` ≥ 3.9) để bắt link/anchor Markdown tương đối bị hỏng, secrets lọt vào repo và merge-conflict marker. CI chạy đúng lệnh này.

```bash
./ops/verify.sh
```

Từ `M1` có mã Python (`src/docu/`, `bench/`); CI chạy thêm `pytest` (cài bằng `uv sync --extra test`). `ruff` và `mypy --strict` thêm sau (xem [CONVENTIONS.md §5](./CONVENTIONS.md#5-quy-trình-pull-request-cicd-code-review--merge)).
