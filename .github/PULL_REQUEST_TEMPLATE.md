## Summary
- <!-- Mô tả ngắn gọn thay đổi này làm gì và tại sao cần -->

## Scope & Key Files
- <!-- Liệt kê các file/module chính bị tác động -->

## Verification Evidence
<!-- Chỉ ghi lệnh đã chạy thực tế và kết quả/SHA/artifact thực đo; tuyệt đối không điền số ước lượng -->
- Local gate: `<!-- e.g. ./ops/verify.sh — PASS -->`
- Eval / benchmark (nếu có): `<!-- lệnh + split (dev/held-out) + Hardware Profile + đường dẫn artifact -->`

## Review & Merge Checklist
- [ ] Tách nhánh từ `origin/main` mới nhất (`feat/`, `fix/`, `docs/`, `refactor/`, `chore/`, `eval/`), không code trực tiếp trên `main`.
- [ ] `./ops/verify.sh` (và test hồi quy liên quan) PASS 100% ở local.
- [ ] Toàn bộ Required Status Checks trên GitHub Actions CI xanh 100%.
- [ ] Đã qua 1 lượt review đối kháng trên diff và xử lý hết finding (nếu có).
- [ ] Đã đồng bộ `STATUS.md` / `LESSONS.md` / `README.md` / ADR nếu đổi trạng thái milestone, quyết định kiến trúc hoặc số đo.
- [ ] Chỉ tinh chỉnh trên `dev`; không chạy `held-out` (chỉ chạy một lần duy nhất cho cả dự án ở cuối `M5`, với cấu hình đăng ký trước).
- [ ] Không lọt secrets, credential, nội dung tài liệu riêng tư, model/chỉ mục; giấy phép model/dataset mới đã được ghi.
