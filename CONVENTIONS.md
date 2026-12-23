# CONVENTIONS — `doc-understanding`

Quy chuẩn kỹ thuật và quy trình làm việc của repo này. Bản này **chuyển thể** từ [AI-Engineer-CV-Roadmap/CONVENTIONS.md](https://github.com/nkthienai-lucky/AI-Engineer-CV-Roadmap/blob/main/CONVENTIONS.md) (bộ tài liệu bắt buộc, trung thực số liệu, PR/CI/review/merge 6 bước) và các repo nhánh LLM ([edge-llm-gateway](https://github.com/nkthienai-lucky/edge-llm-gateway): `STATUS`/`LESSONS`/`docs/0X`/`docs/adr`; [docs-qa](https://github.com/nkthienai-lucky/docs-qa): giao thức đánh giá đóng băng và quy tắc dữ liệu). Phần đặc thù CV (VMS, `CV_*`, `ultralytics`, `openssl-sys`) được thay bằng phần đặc thù hỏi đáp tài liệu.

---

## 1. Cấu trúc tài liệu bắt buộc

Bộ khung gọn có ngay từ `M0` (tránh viết spec cồng kềnh trước khi có baseline), rồi hoàn thiện runbook và hợp đồng chi tiết sau `M2–M4`:

| File / Thư mục | Mục đích | Thời điểm hoàn thiện |
|---|---|---|
| `README.md` | Tổng quan, sơ đồ luồng (Mermaid), hướng dẫn chạy và mục lục docs | `M0` (cập nhật dần) |
| `STATUS.md` | Trạng thái milestone, **Benchmark Ledger** (chỉ số đo thật) và câu hỏi mở | `M0` |
| `LESSONS.md` | §1 Pre-Code Research · §2 Post-Execution Incidents (`YYYY-MM-DD [SUCCESS\|WARNING\|FAILURE]`: What happened / Why / Next time) | `M0` (ghi khi có sự cố/benchmark) |
| `AGENTS.md` | Cổng kiểm chứng local, bố cục repo, luật không tự động hóa được | `M0` |
| `docs/01-PRD-AND-SCOPE.md` | Bài toán (1–2 trang), Goals/Non-Goals, KPI định lượng và milestone | `M0` |
| `docs/02-ARCHITECTURE.md` | Kiến trúc, ngân sách thời gian, chỉ mục, định tuyến, mở rộng | Phác thảo `M0`, chốt sau `M2` |
| `docs/03-EVALUATION-AND-BENCHMARKS.md` | Giao thức đánh giá đóng băng, chỉ số, quy tắc ghi Ledger | `M0`, chốt bộ câu hỏi ở `M1` |
| `docs/adr/ADR-*.md` | Architecture Decision Records: lý do chọn/bỏ từng phương án | `M0` (thêm khi chốt kiến trúc) |
| `docs/research/R*.md` | Ghi chú nghiên cứu trước khi code, tách bạch khỏi số đo của repo | Khi có nghiên cứu mới |
| `docs/audits/YYYY-MM-DD-AUDIT-REPORT.md` | Báo cáo audit độc lập (kiểm nguồn, nhất quán, red-team, ý tưởng), kèm báo cáo gốc trong `docs/audits/YYYY-MM-DD/` | Trước khi chuyển ADR lớn sang `Accepted` |
| `docs/` runbook (`0X-ERROR-CONVENTIONS-LOGGING-AND-RUNBOOKS.md`) | Mã lỗi chi tiết, runbook sự cố | Phác thảo `M2`, chốt `M4` |
| `.github/workflows/ci.yml` & `.github/PULL_REQUEST_TEMPLATE.md` | Hard gate CI khớp `./ops/verify.sh` và mẫu PR chuẩn | `M0` (docs gate), mở rộng ở `M1` |

**ADR:** đánh số tăng dần `ADR-NNN-<slug>.md`, gồm `Trạng thái` (`Proposed` / `Accepted` / `Rejected` / `Deferred` / `Superseded by ADR-NNN`; `Rejected` và `Deferred` ghi kèm lý do và điều kiện mở lại), `Ngày`, `Liên quan`, rồi `Bối cảnh` / `Quyết định` / `Phương án đã cân nhắc` / `Hệ quả`. Chỉ chủ repo chuyển ADR sang `Accepted`.

## 2. Mã lỗi & Structured Logging

- **Mã lỗi thống nhất:** `DOC_<SUBSYSTEM>_<3-DIGIT>`. Subsystem dự kiến: `INGEST` (nhận file, kiểm kích thước/định dạng), `PARSE` (bố cục, OCR), `INDEX` (BM25, vector, chia mảnh), `EMBED`, `RETRIEVE`, `RERANK`, `ROUTE` (bộ định tuyến), `CACHE`, `LLM` (sinh câu trả lời), `CITE` (trích dẫn, kiểm "ngữ cảnh đã đủ"), `API`, `EVAL`. Bảng mã cụ thể được thêm cùng PR đầu tiên dùng tới nó, không đặt trước.
- **Structured JSON Logs:** mỗi service ghi một dòng JSON ra `stdout`, tối thiểu `ts_iso`, `level`, `service`, `request_id`, `error_code`, `msg`, `latency_ms` (khi có), `suppressed_count`.
- **Không log nội dung tài liệu hay câu hỏi thô** ở mức `INFO` trở lên; chỉ log id tài liệu/đoạn và độ dài. Nội dung chỉ xuất hiện trong artifact đánh giá local, không commit.
- **Rate-Limited Error Aggregation:** lỗi lặp trong vòng lặp nạp tài liệu hoặc dưới tải được gộp theo `(service, error_code)` tối đa một log mỗi `10 s`.
- **Credential Scrubbing:** che API key (LLM provider, Gemini, Cohere…), DSN Postgres/Redis, token trong URL và Bearer token trước khi ghi log.

## 3. Ranh giới hệ thống & Tái sử dụng

1. **Đường hỏi không gọi việc nặng:** phân tích PDF, sinh cặp hỏi đáp, agent đọc nhiều vòng chỉ chạy lúc nạp tài liệu hoặc ở nhịp hai (xem [ADR-002](./docs/adr/ADR-002-heavy-work-at-ingest-time-two-beat-response.md)).
2. **Tách nhóm dịch vụ theo khâu:** API không trạng thái, mã hóa câu hỏi, tìm kiếm chia mảnh, xếp hạng lại, LLM; mỗi nhóm mở rộng theo hàng đợi riêng.
3. **Rule of Two/Three:** chỉ trích xuất code dùng chung sang thư viện riêng (hoặc dùng lại từ `docs-qa`) khi phần đó lặp lại thật ở ít nhất hai nơi; không tạo SDK trước.

## 4. Kỷ luật Git, Bản quyền & Trung thực Số liệu

- **Git sạch:** bỏ qua `.venv/`, dữ liệu kho, model (`*.gguf`, `*.onnx`, `*.safetensors`, `*.bin`), chỉ mục (`*.faiss`, `*.usearch`), artifact đánh giá có nội dung tài liệu, và `.env` trong `.gitignore`.
- **Trung thực số liệu:** không ước lượng hay điền sẵn số chất lượng (`Recall`, `nDCG`, `faithfulness`) hay độ trễ (`p50`/`p95`, `TTFT`) vào `STATUS.md` khi chưa chạy script đánh giá/benchmark trên phần cứng thật. Mỗi dòng Ledger có Git SHA, Hardware Profile và artifact. Số nghiên cứu ghi rõ "tự công bố" / "đo độc lập" / "tự đo ngoài repo".
- **Postmortem bắt buộc:** mọi lỗi `P0`/`P1`, câu trả lời bịa có trích dẫn sai, hoặc bẫy môi trường (runtime, lượng tử hóa làm giảm chất lượng, NUMA) ghi vào `LESSONS.md` §2 kèm test hồi quy.
- **Bản quyền model và dữ liệu:** ghi giấy phép của từng model/dataset trước khi đưa vào mặc định; model giấy phép "research only" (ví dụ Qwen Research) chỉ được dùng ở nhánh thử nghiệm.
- **Bảo mật dữ liệu:** mọi lời gọi ra ngoài biên (LLM, reranker, decision model) đi qua cờ `PRIVACY_MODE`. `gateway` cho phép gửi trích đoạn **đã lọc quyền** tới API Gateway nội bộ đã cấu hình (chủ repo đồng ý `2026-12-20`, ADR-004); `strict` (mặc định khi chưa đặt `LLM_GATEWAY_URL`) không gửi gì ra ngoài. Không gọi thẳng API nhà cung cấp, bỏ qua gateway.

## 5. Quy trình Pull Request, CI/CD, Code Review & Merge

### 5.1. Lớp cưỡng chế tự động (Branch Protection + CI)

- **Bảo vệ `main`:** mọi thay đổi sau commit khởi tạo đi qua Pull Request và phải có đủ Required Status Checks xanh. (Bật branch protection trên GitHub là việc chủ repo tự làm trong Settings → Branches; repo đã public nên bật được miễn phí.)
- **`.github/workflows/ci.yml`:**
  - Chỉ trigger trên `push: branches: [main]`, `pull_request: branches: [main]` và `workflow_dispatch`.
  - `concurrency` hủy run cũ của cùng PR khi đẩy commit sửa review.
  - Từ `M1`: cache phụ thuộc (`astral-sh/setup-uv` với `enable-cache: true`).
  - Chạy đúng `./ops/verify.sh`, khớp 1:1 với cổng kiểm chứng local.
- **`./ops/verify.sh` theo giai đoạn:**
  - `M0` (docs-only): `python3 ops/check_docs.py --self-test` và `python3 ops/check_docs.py` (link/anchor tương đối, mẫu secrets, merge-conflict marker; thuần stdlib).
  - Từ `M1`: thêm `ruff format --check .`, `ruff check .`, `mypy --strict`, `pytest tests/unit -q` (giữ dưới `~60 s`). Test cần model thật hoặc mạng được đánh dấu `-m slow` và chạy riêng.
- **Mẫu PR chuẩn:** [.github/PULL_REQUEST_TEMPLATE.md](./.github/PULL_REQUEST_TEMPLATE.md).

### 5.2. Quy trình 6 bước

| Bước | Hành động bắt buộc | Cổng kiểm soát |
|---|---|---|
| **1. Branching** | Tách nhánh từ `origin/main` mới nhất theo prefix `feat/<scope>`, `fix/<scope>`, `docs/<scope>`, `refactor/<scope>`, `chore/<scope>`, `eval/<scope>` (chạy đo, cập nhật Ledger) | Không commit trực tiếp lên `main` |
| **2. Local Gate** | Chạy `./ops/verify.sh` | PASS 100% trước khi `git push` |
| **3. Open PR** | `git push -u origin <branch>`, mở PR vào `main`, điền đủ mẫu PR | Chỉ ghi log/số đo thực tế |
| **4. CI Green** | Theo dõi GitHub Actions tới khi toàn bộ Required Status Checks xanh | Không merge khi CI đỏ hoặc pending |
| **5. Independent Review & Sign-off** | Một lượt review đối kháng độc lập trên diff (logic, edge case, độ trung thực số liệu, rò rỉ dữ liệu/secrets, giấy phép model), comment finding lên PR, vá bằng commit mới trên cùng nhánh, chờ CI xanh lại | **Dừng chờ chủ repo duyệt trước khi merge** (trừ khi đã ủy quyền rõ cho PR đó) |
| **6. Merge & Cleanup** | Chọn đúng kiểu merge, xóa nhánh remote và local, `git pull --ff-only origin main` | Không dùng `--admin` bypass cho việc thường ngày |

- **Kiểu merge:** **Merge commit** cho PR feature/milestone có ghi Git SHA trong `STATUS.md`/`LESSONS.md` (giữ SHA tham chiếu); **Squash** cho PR nhỏ đơn mục đích (`fix`, `docs`, `chore`).
- **Ngoại lệ khẩn cấp:** chỉ dùng `--admin` khi hạ tầng CI sự cố và phải ghi hậu kiểm vào `LESSONS.md`.
- **Commit message:** Conventional Commits (`feat(scope): …`, `fix(scope): …`, `docs(scope): …`, `chore(scope): …`), tiếng Việt hoặc tiếng Anh đều được, giữ nhất quán trong một PR.

## 6. Phiên bản & Phát hành

- SemVer bắt đầu `v0.1.0` khi `M1` có baseline mốc A chạy được. Mỗi bản phát hành qua PR `chore/release-vX.Y.Z`, tag gắn trên merge commit của PR đó, và một dòng trong `STATUS.md` §1 ghi rõ thay đổi hành vi (nếu có).
