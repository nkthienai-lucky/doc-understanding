# Script thí nghiệm xếp hạng lại (M1/M2, `2026-12-21`)

Script thô dùng để ra số trong [docs/benchmarks/2026-12-21-m1-rerank-experiments.md](../../docs/benchmarks/2026-12-21-m1-rerank-experiments.md). **Không qua cổng `ruff`/`mypy`** (loại trừ trong `pyproject.toml`), đường dẫn cứng `/home/user/...`, cần Docling, Ollama (`prep.py`, `e2e*.py`) và mạng tới Hugging Face. Chỉ để tái lập; muốn dùng lâu dài phải viết lại thành mô-đun có test.

Thứ tự: `prep.py` (nạp, lưu ứng viên RRF) → `variants.py` → `models.py` → `sweep*.py` → `e2e*.py` → `inproc.py`; phòng thí nghiệm có cache `lab.py` + `lab1..4.py` (chia đoạn, có/bỏ dấu, tải đồng thời, bỏ qua xếp hạng lại), `toklen.py`; pilot ADR-006: `synth_try.py`, `synth_raw.py`, `synth_run.py` (sinh, lưu ngoài repo), `synth_eval.py`; lần 2: `synth_try4b.py`, `synth_raw4b.py`, `synth_run4b.py` (Qwen3-4B, bị dừng), `synth_eval4b.py` (đánh giá câu hỏi do Claude soạn + lọc khứ hồi).
