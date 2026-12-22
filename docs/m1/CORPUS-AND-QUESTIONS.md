# M1 — Bộ tài liệu và bộ câu hỏi đầu tiên

- **Trạng thái:** bộ tài liệu **đã chốt** (`2026-12-20`, chủ repo chọn luật lao động); đã tải và ghi manifest ở [eval/CORPUS-MANIFEST.md](../../eval/CORPUS-MANIFEST.md); chờ chốt người viết câu hỏi và máy đo. Hướng dẫn viết câu hỏi: [eval/GUIDELINE.md](../../eval/GUIDELINE.md)
- **Ngày:** `2026-12-20`

## 1. Bộ tài liệu đề xuất

Chủ repo chưa có kho riêng (Q1). Đề xuất bộ khởi đầu là **văn bản luật tiếng Việt về lao động**:

| Văn bản | Số hiệu |
|---|---|
| Bộ luật Lao động 2019 | `45/2019/QH14` |
| Luật Bảo hiểm xã hội 2024 | `41/2024/QH15` |

**Vì sao chọn:**
- **Được dùng tự do:** văn bản quy phạm pháp luật không thuộc phạm vi bảo hộ quyền tác giả (Điều 15 Luật Sở hữu trí tuệ).
- **Đủ khó cho tìm kiếm:** hai văn bản dài, cùng chủ đề nên nhiều từ trùng nhau (lương, hợp đồng, người sử dụng lao động), có điều khoản dẫn chéo, có số liệu và mốc thời gian.
- **Dễ chấm:** mỗi đáp án nằm ở một điều, khoản cụ thể, nên bằng chứng vàng rõ ràng.
- **Gần nhu cầu thật:** hỏi đáp chính sách nhân sự là một trường hợp dùng phổ biến.

**Nguồn tải:** bản chính thức trên Cơ sở dữ liệu quốc gia về văn bản pháp luật (vbpl.vn) hoặc Cổng thông tin điện tử Chính phủ. Cần bản PDF **có lớp chữ**; bản scan sẽ trượt cổng kiểm chữ có dấu (`check_diacritics`), giống file Toán tiếng Việt của docs-qa, và OCR nằm ngoài mốc gốc (Q4).

**Không commit tài liệu:** repo chỉ ghi tên file, số hiệu, nguồn và SHA-256 (AGENTS.md).

## 2. Bộ câu hỏi

[docs/03 §2–3](../03-EVALUATION-AND-BENCHMARKS.md#2-các-tập-dữ-liệu) quy định `dev` và `held-out` là câu hỏi **thật, viết tay** bởi người hiểu nghiệp vụ, và câu sinh bằng model **không bao giờ** vào hai tập này. Vì vậy có hai đường:

1. **Bộ `dev` thật:** chủ repo (hoặc người được chỉ định) viết 100–200 câu theo `eval/GUIDELINE.md`, mỗi câu có đáp án, điều/khoản và đoạn văn chứa đáp án; ít nhất 15% câu không có đáp án trong kho. Số đo trên bộ này mới vào Benchmark Ledger.
2. **Bộ `smoke` (tạm):** Claude soạn khoảng 60 câu từ chính văn bản để chạy thử harness và có số tham khảo sớm. Bộ này ghi rõ là do model soạn, không thay `dev`, và số của nó không vào Ledger.

## 3. Máy đo

Harness cần Ollama, Docling và tải model từ Hugging Face. Môi trường cloud mà Claude đang dùng chặn `huggingface.co` và các trang `.gov.vn`, nên số đo phải chạy trên máy của chủ repo hoặc máy mục tiêu (Q9). Số trên máy dev được ghi là "máy dev", không thay cho số trên máy mục tiêu.
