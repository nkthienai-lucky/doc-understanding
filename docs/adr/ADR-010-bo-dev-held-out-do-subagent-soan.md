# ADR-010 — Bộ `dev` và `held_out` do subagent Claude soạn thay cho câu hỏi thật

- **Trạng thái:** Accepted (`2026-12-22`; chủ repo duyệt qua chỉ đạo trực tiếp: "cảm thấy ok thì duyệt đi" và giao quyền tự chốt cỡ `held_out`)
- **Ngày:** `2026-12-22`
- **Nguồn:** chỉ đạo của chủ repo ngày `2026-12-22` ("cho các subagent chuyên gia làm đi, không tự làm đâu, quá mất thời gian"); [docs/03 §2–3](../03-EVALUATION-AND-BENCHMARKS.md); câu hỏi mở Q12 ở [STATUS.md](../../STATUS.md).

## Bối cảnh
`docs/03` quy định `dev` (100–200 câu) và `held_out` phải là câu hỏi **thật, viết tay**, và câu hỏi do model sinh **không bao giờ** vào hai tập này. Chưa có người nào viết bộ đó (Q12), nên mọi số đo từ vòng 1 đến nay dùng bộ `smoke` 112 câu do model soạn và không vào Ledger. Chủ repo chỉ đạo dùng các subagent Claude chuyên gia soạn `dev` và `held_out` để không phải chờ.

## Quyết định
1. Soạn **150 câu `dev`** và **100 câu `held_out`** cho hai văn bản công khai đang dùng (Bộ luật Lao động `45/2019/QH14`, Luật BHXH `41/2024/QH15`), do 10 subagent Claude viết song song theo [eval/GUIDELINE.md](../../eval/GUIDELINE.md) (mỗi agent một phần văn bản và loại câu; `held_out` do nhóm agent khác, phần văn bản khác, không đọc `dev`). Mỗi câu ghi `origin: "claude-subagent"`.
2. Cỡ `held_out` = **100 câu** được chốt (`2026-12-22`): chủ repo giao quyền tự quyết ("held out như nào chả được"); chọn 100 để cùng cỡ xấp xỉ `dev` (khoảng tin cậy của hiệu MRR@5 ghép cặp ở cỡ này rộng ~±0,05–0,07, đủ phân biệt chênh lệch cỡ 0,05). Đổi cỡ sau khi đã chạy `held_out` là không được phép.
3. Quy trình bảo đảm chất lượng trước khi đóng băng: (a) bộ kiểm cơ học `check.py` (span nguyên văn trong một khối, trang đúng, đủ loại, không trùng); (b) loại 5 câu gần trùng bộ `smoke`/trùng nhau và viết lại; (c) **5 giám khảo Claude độc lập** thẩm định từng câu (tự rút đáp án từ điều luật rồi so với đáp án vàng); (d) một agent áp dụng sửa đổi; (e) kiểm lại độ phủ `gold_spans` trong chính các đoạn 512/64 (199/199 và 142/142) và `DOCS_POLICY` (`python -m docu.eval.dataset`).
4. Đóng băng cách chia và nội dung bằng `eval/split.json` (`sha256` cách chia, `content_sha256` nội dung); kiểm bằng `docu.eval.dataset.verify_split`.
5. Số đo trên bộ này **phải ghi rõ** "`dev` do model soạn (ADR-010)" ở mọi nơi trích dẫn, không trình bày như số trên câu hỏi người dùng thật.

## Kết quả thẩm định (lượt đầu)
| Tập | câu | `ok` | `fix` | `drop` |
|---|---|---|---|---|
| `dev` | 150 | 146 | 4 | 0 |
| `held_out` | 100 | 86 | 13 | 1 |

Các câu `fix` chủ yếu sai số khoản/điểm trong đáp án vàng (tệp luật trích xuất không đánh số khoản), thiếu một span bằng chứng, hoặc câu hỏi mơ hồ; câu `drop` là một câu ngoài phạm vi mà Luật BHXH thực ra có áp dụng (sĩ quan công an). Mọi sửa đổi đã áp dụng; trong đáp án vàng, phần số khoản/điểm không kiểm chứng được chỉ còn viện dẫn số Điều.

## Hệ quả và rủi ro
- Người viết và người thẩm định cùng họ mô hình: lỗi hệ thống (hiểu sai một quy định, thiên lệch giọng văn) có thể đồng thời lọt qua cả hai; thẩm định chỉ là kiểm một lượt, không có người thật.
- Chỉ hai văn bản, một lĩnh vực; câu hỏi cùng một "giọng" nên khó hơn/dễ hơn người dùng thật theo hướng khó đoán trước. Số tuyệt đối không dùng được để hứa hẹn chất lượng với người dùng thật.
- `dev` và `held_out` cùng khai thác hai văn bản này (đếm trên bộ đã đóng băng: **45/142** `gold_span` của `held_out` trùng nguyên văn với `dev`, 51/142 nếu tính chứa nhau; 40/84 câu trong phạm vi có ít nhất một span trùng): hai tập tương quan, `held_out` không độc lập với `dev`. Số đo tách theo nhóm ở [held-out](../benchmarks/2026-12-23-held-out.md).
- `held_out` nằm trong repo công khai (`eval/held_out/`): không được dùng để tinh chỉnh; chỉ chạy **một lần** cho giao thức v1 (AGENTS.md ghi "cuối M5"; thực tế đã chạy sớm `2026-12-23` theo chỉ đạo của chủ repo). Việc để trong repo là đánh đổi giữa tính bền vững (container tạm thời) và độ "mù"; nếu chủ repo muốn giữ kín, chuyển ra ngoài repo và chỉ giữ `eval/split.json`.
- Không thay thế mục tiêu cuối: bộ câu hỏi **thật** (Q12) vẫn cần khi có đợt dùng thử; khi đó bộ này trở thành bộ hồi quy.

## Phương án đã cân nhắc
- Chờ câu hỏi thật: chính xác nhất nhưng chặn mọi số đo vào Ledger trong thời gian chờ.
- Tự viết bằng người trong nhóm: chậm; chủ repo đã từ chối.
