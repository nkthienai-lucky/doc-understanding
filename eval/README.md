# Bộ câu hỏi đánh giá

| Thư mục / tệp | Nội dung |
|---|---|
| `smoke/questions.jsonl` | 112 câu do model soạn (kiểm nhanh, **không** phải `dev`) |
| `dev/questions.jsonl` | 150 câu `dev` (`fact` 40, `rare_keyword` 25, `reasoning` 30, `multi_chunk` 30, `out_of_scope` 25) do subagent Claude soạn, [ADR-010](../docs/adr/ADR-010-bo-dev-held-out-do-subagent-soan.md) |
| `held_out/questions.jsonl` | 100 câu `held_out` (28/16/20/20/16). **Không dùng để tinh chỉnh, không đọc để chỉnh cấu hình; chỉ chạy một lần ở cuối M5** (AGENTS.md) |
| `split.json` | cách chia đã đóng băng (`sha256` các id, `content_sha256` nội dung) |
| `CORPUS-MANIFEST.md` | nguồn và SHA-256 hai văn bản luật (PDF không commit) |

Kiểm lại: `PYTHONPATH=src python -c "from pathlib import Path; from docu.eval.dataset import load_questions, verify_split; q = load_questions(Path('eval/dev/questions.jsonl')) + load_questions(Path('eval/held_out/questions.jsonl')); verify_split(q, Path('eval/split.json')); print('ok')"`.
Kiểm chính sách: gộp hai tệp rồi `python -m docu.eval.dataset <tệp>` (xem `docs/03`).
Mọi câu có `origin: "claude-subagent"`: đây là bộ do model soạn, không phải câu hỏi người dùng thật.
