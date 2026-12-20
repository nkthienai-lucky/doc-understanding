# 03 — Giao thức Đánh giá & Benchmark (`doc-understanding`)

- **Ngày lập:** `2026-12-20`
- **Trạng thái:** `M0 Draft` — bộ câu hỏi chốt ở `M1`
- **Kế thừa:** giao thức đóng băng của [docs-qa](https://github.com/nkthienai-lucky/docs-qa) (dev/held-out, tối đa ba vòng tinh chỉnh) và gợi ý chia loại câu hỏi của LaRA, ViDoRe V3 trong [R02](./research/02-RAG-IMPROVEMENT-PAPERS.md)

---

## 1. Vì sao cần bộ đánh giá riêng

Chưa benchmark công khai nào có PDF tiếng Việt, và phần lớn số trong R01–R03 là tự công bố trên tiếng Anh hoặc tiếng Trung. Mọi lựa chọn model (parser, embedding, reranker, LLM, bộ định tuyến) được quyết định trên bộ này.

## 2. Bộ câu hỏi

- **Kích thước:** 100–200 câu hỏi thật trên tài liệu của dự án, mỗi câu có **đoạn đúng** (tài liệu, trang, vị trí) và **câu trả lời đúng**.
- **Loại câu** (gắn nhãn từng câu): tra cứu một chi tiết · nhiều bước · tổng hợp · bảng và số liệu · biểu đồ/hình · **không có đáp án trong kho** (để đo từ chối đúng).
- **Chia:** `dev` (tinh chỉnh) và `held-out` (chỉ chạy cuối milestone). File chia (`eval/split.json`) commit một lần và không sửa sau khi đã tinh chỉnh.
- **Dữ liệu riêng tư:** nếu câu hỏi hoặc đoạn đúng chứa nội dung tài liệu không được công khai, file đó **không commit**; repo chỉ lưu id và hash, bản đầy đủ để local.

## 3. Quy tắc đóng băng

1. Tinh chỉnh chỉ trên `dev`, **tối đa ba vòng** mỗi milestone.
2. Các cấu hình đem so phải dùng chung `top_k` cuối và **prompt hash**.
3. `held-out` chạy **một lần** ở cuối milestone, với mọi cấu hình đã đăng ký trước. Nếu lần chạy bị gián đoạn, ghi rõ trong `LESSONS.md` §2 và trong Ledger rằng đó không phải lần chạy đầu "sạch".
4. Ngưỡng chấp nhận (ví dụ "không giảm nDCG@10 quá X điểm") được ghi **trước khi** chạy so sánh.
5. Sau khi pipeline đổi, số cũ trong Ledger được đánh dấu là baseline lịch sử, không trộn với số mới.

## 4. Chỉ số

| Nhóm | Chỉ số | Khi nào đo |
|---|---|---|
| Tìm kiếm | Recall@20, Recall@100 (trước xếp hạng lại), nDCG@10, MRR@10 (sau xếp hạng lại) | Từ `M1` |
| Trả lời | Faithfulness, độ đúng câu trả lời, tỉ lệ câu có trích dẫn hợp lệ | Từ `M3` |
| Từ chối | Tỉ lệ từ chối đúng / từ chối sai (Trust-Score hoặc tương đương) | Từ `M3` |
| Độ trễ | p50/p95 mốc A, B, C và từng khâu; đo ở 1 / 8 / 32 người dùng đồng thời | Từ `M1` |
| Tải | Tỉ lệ trúng bộ đệm, tỉ lệ dừng ở mốc A, p95 ở QPS cao điểm | Từ `M4` |

So sánh giữa hai cấu hình báo kèm khoảng tin cậy (paired bootstrap) khi bộ câu hỏi đủ lớn.

## 5. Quy tắc benchmark độ trễ

- Đo trên **đúng loại máy sẽ thuê**, ghi Hardware Profile: CPU (model, số nhân/luồng, AVX-512/AMX), RAM, số NUMA node, hệ điều hành, phiên bản runtime (llama.cpp commit, ONNX Runtime, OpenVINO).
- Khởi động nóng (model nạp sẵn, bỏ ~50 lần chạy đầu), ghim luồng, ghi số luồng.
- Báo p50 và p95 với số lần đo; artifact JSON/log commit dưới `docs/benchmarks/` (không chứa nội dung tài liệu).
- Không dùng model trọng số ngẫu nhiên cho số chất lượng; số độ trễ từ model ngẫu nhiên chỉ được ghi là "tham khảo", không vào Ledger.

## 6. Quy tắc ghi Ledger

Mỗi dòng trong [STATUS.md §2](../STATUS.md#2-benchmark-ledger-verified-real-measurements) có: chỉ số, split, kết quả, Git SHA, Hardware Profile (với độ trễ), đường dẫn artifact. Không có đủ thì để `TBD`.
