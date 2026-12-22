# Nhật ký các vòng tinh chỉnh trên `dev` (giao thức v1)

Quy tắc (`AGENTS.md`, `docs/03`): tinh chỉnh **chỉ trên `dev`**, tối đa **3 vòng** cho mỗi phiên bản giao thức; mỗi vòng đăng ký cấu hình và tiêu chí chấp nhận **trước khi chạy**. `held_out` không được dùng ở đây. Bộ `dev` là bộ do model soạn ([ADR-010](../adr/ADR-010-bo-dev-held-out-do-subagent-soan.md)); máy đo: VM 4 vCPU `Intel Xeon @ 2,80 GHz` không AMX (số đo chậm hơn máy AMX, không ảnh hưởng chất lượng).

Đường cơ sở (Ledger, `3f44faa`/`27f7158`): truy xuất mặc định (lai + RRF, `Vietnamese_Embedding`, đoạn 512/64, khôi phục dấu `unigram_weight` 1,5, không xếp hạng lại) trên 125 câu `dev` trong phạm vi: Hit@5 0,952, MRR@5 0,852; không dấu 0,952 / 0,824.

## Vòng 1 (đăng ký trước khi chạy, `2026-12-22`)

- **Câu hỏi:** xếp hạng lại bằng `BAAI/bge-reranker-v2-m3` chấm cửa sổ tốt nhất 160 từ (`rerank_n = 6`, bỏ qua khi hai nhánh đồng ý) có cải thiện đáng kể MRR@5 trên `dev` so với không xếp hạng lại không? (Trên bộ `smoke` vòng 23–24 cho dMRR +0,02…+0,06.)
- **Cấu hình thử:** `python -m bench.pipeline_eval --rerank-model BAAI/bge-reranker-v2-m3 --rerank-window 160 --rerank-n 6 --also-unaccented` trên `eval/dev/questions.jsonl`.
- **Tiêu chí chấp nhận (đăng ký trước):** khoảng tin cậy 95% (bootstrap ghép cặp) của dMRR@5 so với không xếp hạng lại **loại trừ 0** trên bộ có dấu **và** dMRR của bộ không dấu không âm. Nếu đạt, giữ xếp hạng lại là **tùy chọn khuyến nghị** (vẫn tắt mặc định vì độ trễ), không đổi mặc định. Nếu không đạt, ghi kết quả âm.
- **Không đổi gì khác** trong vòng này (đoạn, bộ nhúng, trọng số khôi phục dấu giữ nguyên).
