# ADR-005 — Lọc quyền trong tìm kiếm; bộ đệm và ngân hàng câu hỏi theo khóa quyền và phiên bản kho

- **Trạng thái:** Accepted (`2026-12-20`, chủ repo duyệt; áp dụng dù Q8 trả lời thế nào: khi chỉ có một tenant, `acl_scope` là một giá trị chung nhưng khóa bộ đệm vẫn gồm `index_version`)
- **Ngày:** `2026-12-20`
- **Nguồn:** [audit 2026-12-20](../audits/2026-12-20-AUDIT-REPORT.md) (red-team C1, C2; nhất quán Critical #2; ý tưởng E1), [vCache](https://arxiv.org/abs/2502.03771v4), [ACORN](https://arxiv.org/abs/2403.04871v1)

## Bối cảnh
Bản M0 đặt "lọc quyền 5 ms" sau khi gộp top-k, và bộ đệm câu trả lời / cặp hỏi đáp soạn sẵn không có quyền hay phiên bản kho trong khóa. Hệ quả: người chỉ được đọc một phần nhỏ kho nhận kết quả rỗng hoặc sai; câu trả lời của người A có thể được trả cho người B và trích tài liệu B không được đọc; tài liệu mới có thể làm câu trả lời trong bộ đệm lỗi thời. Embedding coi "2023" và "2024", "điều 5" và "điều 15" gần như giống nhau. Thử nghiệm của AWS ở ngưỡng 0,95 có khoảng 7% câu trúng bộ đệm bị trả sai.

## Quyết định
1. Mọi bản ghi chỉ mục mang `tenant`, `acl_scope`, `doc_version`. Lọc quyền **bên trong** BM25 và vector search; khi tập được đọc quá nhỏ thì chuyển sang quét trực tiếp tập đó. Chia chỉ mục theo tenant/bộ sưu tập khi Q8 cho thấy có nhiều tenant.
2. **Bộ đệm kết quả tìm kiếm** (khớp chính xác): khóa = `tenant` + `acl_scope_hash` + câu đã chuẩn hóa + `index_version`.
3. **Bộ đệm câu trả lời gần nghĩa** chỉ bật khi đo được tỉ lệ trả sai dưới ngưỡng đăng ký trước (gợi ý ≤ 1%): ngưỡng riêng cho từng mục (kiểu vCache), khớp chính xác số, ngày, số điều luật và phủ định, xóa theo `doc_version` khi tài liệu đổi.
4. Mỗi lần trúng bộ đệm hoặc ngân hàng câu hỏi, kiểm lại quyền của mọi tài liệu được trích trước khi trả.
5. Ledger báo **cả** tỉ lệ trúng và tỉ lệ trả sai.

## Phương án đã cân nhắc
- **Lọc sau top-k:** rẻ nhưng sai khi người dùng chỉ đọc được phần nhỏ kho.
- **Một ngưỡng cosine chung cho bộ đệm:** vCache báo ngưỡng riêng từng mục cho tỉ lệ trúng cao hơn tới 12,5 lần và lỗi thấp hơn tới 26 lần (tự công bố, B).

## Hệ quả
- **Tích cực:** sửa một lỗi đúng/sai và bảo mật trước khi có code.
- **Đánh đổi:** tỉ lệ trúng bộ đệm thấp hơn; khóa phức tạp hơn; cần tập cặp khó để đo lỗi bộ đệm.

## Cổng thử trên `dev`
Tỉ lệ trả sai của bộ đệm trên cặp diễn đạt lại và cặp khó ≤ ngưỡng đăng ký; không có câu trả lời nào trích tài liệu ngoài `acl_scope` của người hỏi trong bộ kiểm thử quyền.
