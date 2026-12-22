# M1 — Phần dùng lại từ docs-qa

- **Trạng thái:** `M1 In progress`
- **Ngày:** `2026-12-20`
- **Quyết định:** chủ repo chọn "dùng lại docs-qa" (`2026-12-20`): chép bộ đánh giá, quy tắc trích dẫn và phần đọc PDF, rồi đo chính docs-qa trên CPU làm mốc gốc.
- **Nguồn:** [docs-qa](https://github.com/nkthienai-lucky/docs-qa) commit `398631f` (v0.2.0), cùng chủ repo. docs-qa không có file giấy phép riêng; chủ repo cho phép dùng lại mã này trong repo MIT.

## 1. Đã chép

| docs-qa | Ở đây | Thay đổi |
|---|---|---|
| `corpus.py` (chuẩn hóa NFC, bỏ dấu, kiểm tỉ lệ âm tiết có dấu) | `src/docu/corpus.py` | Không |
| `chunking.py` (đoạn theo trang, gộp mục tới 512 token khoảng trắng) | `src/docu/chunking.py` | Không |
| `bm25.py` (token âm tiết có dấu + không dấu + cặp âm tiết, RRF) | `src/docu/bm25.py` | Không |
| `generation.py` (câu từ chối cố định, hợp đồng trích dẫn `[N]`, bộ sinh chuẩn OpenAI) | `src/docu/generation.py` | `Hit` lấy từ `docu.types` thay vì `store` (bỏ phụ thuộc PostgreSQL) |
| `provider_http.py` (gọi HTTP an toàn tới nhà cung cấp chuẩn OpenAI) | `src/docu/provider_http.py` | Không; dùng cho adapter gateway (ADR-004) |
| `parse.py` (Docling trong tiến trình riêng, giới hạn trang và thời gian) | `src/docu/parse.py` | Không; Docling là phần cài thêm `parse` |
| `eval/dataset.py`, `eval/metrics.py`, `eval/stats.py` (đóng băng tập, Recall/MRR theo span, bootstrap ghép cặp) | `src/docu/eval/` | Không |
| Test tương ứng (corpus, chunking, bm25, rrf, generation, provider_http, parse, dataset, metrics, stats) | `tests/` | Đổi tên gói; 4 test cần PDF thật và Docling bị bỏ qua khi chưa cài Docling |

`src/docu/types.py` giữ `Hit` và `DocumentInfo` của docs-qa mà không kéo theo kho PostgreSQL.

## 2. Chưa chép, và vì sao

| docs-qa | Lý do |
|---|---|
| `store.py` (PostgreSQL + pgvector) | Kho ở đây theo ADR-001/005 (lọc quyền trong máy tìm kiếm); chọn ở `M1–M2` sau khi có số đo |
| `retrieval.py`, `rerank.py`, `embedding.py` | Harness mốc gốc gọi thẳng bản của docs-qa để số đo là của docs-qa; bản riêng viết lại khi đổi cách tìm kiếm |
| `pipeline.py`, `api.py`, `ui.py`, `runtime.py` | Chưa tới `M3` |
| `eval/runner.py`, `report.py`, `judges.py` | Gắn với pipeline có LLM và Ragas; chép khi đo câu trả lời ở `M3` |

## 3. Chỗ phải sửa ở M1

- **Câu hỏi chưa có mã tài liệu:** `Question` của docs-qa chỉ có `gold_pages` cho một tài liệu. Với kho nhiều tài liệu, trang bị trùng, nên đo theo `gold_spans` (đoạn văn chứa đáp án, đúng như docs/03 §3 mục 5) và thêm trường tài liệu ở phiên bản giao thức đầu tiên.
- **Nhãn loại câu khác nhau:** docs-qa dùng `fact`, `reasoning`, `multi_chunk`, `rare_keyword`, `out_of_scope`; [docs/03 §3](../03-EVALUATION-AND-BENCHMARKS.md#3-quy-trình-tạo-bộ-câu-hỏi) dùng tra cứu, nhiều bước, tổng hợp, bảng, hình, không có đáp án. Thống nhất khi viết `eval/GUIDELINE.md`.
- **Bỏ dấu trước khi nhúng:** docs-qa bỏ dấu cả câu hỏi lẫn đoạn trước khi tính vector, và README của docs-qa ghi việc này chưa được thử trên tiếng Việt. Mốc gốc đo đúng như vậy; ADR-007 quyết lại sau khi có số.
- **Cổng kiểm tra:** đã xong (`2026-12-20`): `./ops/verify.sh` chạy docs gate, `ruff format --check`, `ruff check`, `mypy --strict src bench tests` và `pytest`; CI chạy đúng script này. Riêng `tests/` được nới `disallow_untyped_defs` và một số mã lỗi trong `pyproject.toml` vì dùng đối tượng giả nhỏ; `src/` và `bench/` giữ `--strict` đầy đủ.

## 4. Harness mốc gốc

[`bench/docs_qa_baseline.py`](../../bench/docs_qa_baseline.py) chạy mã của chính docs-qa (gói `docsqa` cài từ bản clone) trên CPU:

- đọc PDF bằng Docling, cắt đoạn 512/64, nhúng bằng Ollama `qwen3-embedding:0.6b`, xếp hạng lại bằng `BAAI/bge-reranker-v2-m3` trên CPU;
- bốn cấu hình V1, V2a, V2b, V2b không rerank, dựng y như `docsqa.api`;
- đo Hit@5, Recall@5, MRR@5 theo span và độ trễ p50/p95 cho từng bước (nhúng câu hỏi, rerank, phần còn lại), sau 50 lượt chạy nóng, lấy lần nhanh nhất trong 3 lần;
- kho trong bộ nhớ, tìm vector **chính xác** thay cho pgvector HNSW: kết quả không kém HNSW và không có vòng gọi cơ sở dữ liệu, nên độ trễ bước vector là **cận dưới** của docs-qa thật;
- không gọi LLM (đo ở `M3` qua gateway, ADR-004), không chạy `held-out`, và từ chối ghi kết quả vào trong repo.

Logic harness có test với bộ nhúng giả ([`tests/bench/`](../../tests/bench/test_docs_qa_baseline.py)); số thật cần máy có Ollama, Docling và mạng tới Hugging Face.

**Cách chạy** (trên máy có Ollama đã kéo `qwen3-embedding:0.6b`, và clone docs-qa cạnh repo này):

```bash
uv sync --extra test
uv pip install -e ../docs-qa
uv run python bench/docs_qa_baseline.py --pdf-dir ~/corpus-m1 \
    --questions ~/m1-questions.jsonl --out ~/m1-runs/run-001 --threads 8
```

Kết quả nằm ở `--out` (`summary.md`, `summary.json`, `rows.jsonl`); chỉ bản tóm tắt không chứa nội dung tài liệu được đưa vào `docs/benchmarks/` qua PR (docs/03 §6).
