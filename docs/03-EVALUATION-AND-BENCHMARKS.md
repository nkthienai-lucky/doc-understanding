# 03 — Giao thức Đánh giá & Benchmark (`doc-understanding`)

- **Ngày lập:** `2026-12-20` · **Sửa lần 1:** `2026-12-20` theo [báo cáo audit](./audits/2026-12-20-AUDIT-REPORT.md)
- **Trạng thái:** đang áp dụng cho giao thức `v1` (`eval/protocol-v1/`). Bộ `dev` 150 câu và `held_out` 100 câu do model soạn ([ADR-010](./adr/ADR-010-bo-dev-held-out-do-subagent-soan.md), `Accepted`); ngưỡng §7 một phần được điền muộn (sau các vòng tinh chỉnh, xem `LESSONS.md` §2); `held-out` đã chạy một lần cho `v1`
- **Kế thừa:** giao thức đóng băng của [docs-qa](https://github.com/nkthienai-lucky/docs-qa) và gợi ý chia loại câu hỏi của LaRA, ViDoRe V3 trong [R02](./research/02-RAG-IMPROVEMENT-PAPERS.md)

---

## 1. Vì sao cần bộ đánh giá riêng

Chưa benchmark công khai nào có PDF tiếng Việt, và phần lớn số trong R01–R04 là tự công bố trên tiếng Anh hoặc tiếng Trung. Mọi lựa chọn model (parser, embedding, reranker, LLM, bộ định tuyến, bộ đệm) được quyết định trên bộ này.

## 2. Các tập dữ liệu

| Tập | Dùng để | Nguồn câu hỏi |
|---|---|---|
| `train` | Huấn luyện bộ định tuyến, LambdaMART, ngưỡng bộ đệm, reranker chưng cất | Câu hỏi sinh tại lúc nạp (ADR-006) và câu hỏi thật không nằm trong `dev`/`held-out` |
| `dev` | Tinh chỉnh và so sánh cấu hình | 100–200 câu hỏi **thật**, viết tay |
| `held-out` | Kết luận cuối cùng | Câu hỏi **thật**, viết tay, cùng quy trình với `dev` |
| `dev-unaccented`, `dev-typo` | Đo độ bền với câu gõ không dấu và gõ sai (ADR-007) | Sinh tự động từ `dev`, không phải câu mới |

Câu hỏi sinh bằng model **không bao giờ** vào `dev` hay `held-out`. **Ngoại lệ có chủ đích (`2026-12-22`):** chủ repo chỉ đạo dùng subagent Claude soạn bộ `dev` (150 câu) và `held_out` (100 câu) cho hai văn bản luật công khai để không phải chờ câu hỏi thật; ghi ở [ADR-010](./adr/ADR-010-bo-dev-held-out-do-subagent-soan.md) (trạng thái `Accepted`), kèm các rủi ro. Số đo trên bộ này phải nêu rõ nguồn gốc.

## 3. Quy trình tạo bộ câu hỏi

1. **Ai viết:** người hiểu nghiệp vụ của kho (chủ repo chỉ định), theo một hướng dẫn viết câu hỏi ghi trong `eval/GUIDELINE.md` (tạo ở `M1`).
2. **Mỗi câu có:** câu hỏi, câu trả lời đúng, **bằng chứng vàng** (tài liệu, trang vật lý, đoạn văn chứa đáp án) và nhãn loại.
3. **Loại câu** (tối thiểu mỗi loại 15 câu, hoặc ghi rõ nếu kho không có loại đó): tra cứu một chi tiết · nhiều bước · tổng hợp · bảng và số liệu · biểu đồ/hình · **không có đáp án trong kho** (tối thiểu 15% tổng số câu).
4. **Gắn nhãn hai lần** cho ít nhất 20% số câu, đo độ đồng thuận (Cohen's κ), người thứ ba phân xử chỗ lệch.
   *Tình trạng thực tế:* bộ `dev`/`held_out` hiện tại do model soạn và được 5 giám khảo Claude cùng họ mô hình thẩm định một lượt (ADR-010); **chưa đo Cohen's κ** giữa người với người hay giữa giám khảo với người, và độ phủ giám khảo cùng họ với người soạn nên lỗi hệ thống có thể lọt cả hai. Mục này chưa được đáp ứng.
   *Kiểm tự động:* `docu.eval.dataset.validate_dataset(questions, DOCS_POLICY)` kiểm các quy tắc đo được của mục này (100–200 câu `dev`, mỗi loại ≥ 15 câu, ≥ 15% câu không có đáp án trong kho, mỗi loại có mặt ở cả `dev` và `held_out`, câu trong phạm vi phải có bằng chứng vàng) và `freeze_split` đóng băng cách chia; chạy bằng dòng lệnh `python -m docu.eval.dataset <câu hỏi>.jsonl [--policy docs|pilot] [--freeze split.json]` (in số câu theo `dev`/`held_out` và loại, rồi `OK` hoặc `INVALID: <lý do>`); chính sách thử nghiệm cũ (40–60 câu) vẫn là mặc định để tương thích bộ `smoke`. Cỡ `held_out` = 100 câu (chốt ở ADR-010); chính sách chỉ đòi mỗi loại có mặt.
5. **Đúng bằng chứng** được tính khi đoạn trả về chứa đoạn văn bằng chứng vàng (span containment), không tính theo id đoạn (vì cách chia đoạn sẽ đổi).
6. **Dữ liệu riêng tư:** nếu câu hỏi hoặc bằng chứng chứa nội dung tài liệu không công khai, file đó **không commit**; repo chỉ lưu id và hash SHA-256.

## 4. Quy tắc đóng băng

1. Mỗi phiên bản giao thức (`eval/protocol-vN/`) đóng băng file chia tập và hash SHA-256 nội dung câu hỏi; đổi bộ câu hỏi là tạo phiên bản mới.
2. Tinh chỉnh chỉ trên `dev`, **tối đa ba vòng cho mỗi phiên bản giao thức**.
3. Các cấu hình đem so phải dùng chung `top_k` cuối và **prompt hash**.
4. **`held-out` chạy một lần cho mỗi phiên bản giao thức (v1: đã chạy `2026-12-23`, sớm hơn cuối `M5` theo chỉ đạo của chủ repo), kế hoạch ban đầu là ở cuối `M5`**, với danh sách cấu hình và cấu hình mặc định đăng ký trước trong `eval/protocol-vN/registered-configs.json`. Không "dò" `held-out` trước đó. Nếu lần chạy bị gián đoạn, ghi rõ trong `LESSONS.md` §2 và trong Ledger rằng đó không phải lần chạy đầu "sạch".
5. Ngưỡng chấp nhận (§7) được ghi **trước khi** chạy so sánh.
6. Sau khi pipeline đổi, số cũ trong Ledger được đánh dấu là baseline lịch sử, không trộn với số mới.
7. Model chấm (LLM-as-judge) chạy tại chỗ mặc định; chỉ dùng API chấm khi chủ repo xác nhận được gửi nội dung kho ra ngoài.

## 5. Chỉ số

| Nhóm | Chỉ số | Khi nào đo |
|---|---|---|
| Tìm kiếm | Recall@20, Recall@100 (trước xếp hạng lại), nDCG@10, MRR@10 (sau xếp hạng lại) | Từ `M1` |
| Mốc A | Hit@1 bằng chứng, độ đúng của phần tô đậm / đoạn trả lời, tỉ lệ "không tìm thấy" đúng trên câu không có đáp án | Từ `M1` |
| Trả lời | Faithfulness, độ đúng câu trả lời, context recall (mốc tham chiếu của `docs-qa`: faithfulness > 0,8, context recall > 0,7, không phải cam kết), tỉ lệ câu có trích dẫn hợp lệ | Từ `M3` |
| Từ chối | Tỉ lệ từ chối đúng / từ chối sai (Trust-Score hoặc tương đương) | Từ `M3` |
| Bộ định tuyến | Tỉ lệ dừng ở mốc A **và** tỉ lệ dừng sai (câu cần tổng hợp bị trả bằng đoạn trích), theo từng loại câu | Từ `M4` |
| Bộ đệm | Tỉ lệ trúng **và** tỉ lệ trả sai, đo trên cặp diễn đạt lại và cặp khó (khác số, ngày, số điều, phủ định) | Từ `M4` |
| Độ trễ | p50/p95 mốc A, B, C và từng khâu | Từ `M1` |
| Tải | p95 mốc A ở QPS cao điểm, kiểm thử **vòng mở** (open-loop) trên kho đủ cỡ | `M5` |

So sánh giữa hai cấu hình báo kèm khoảng tin cậy (paired bootstrap).

## 6. Quy tắc benchmark độ trễ

- Đo trên **đúng loại máy sẽ thuê** (Q9), ghi Hardware Profile: CPU (model, số nhân vật lý / luồng, AVX-512/AMX), RAM, số NUMA node, hệ điều hành, phiên bản runtime (llama.cpp commit, ONNX Runtime, OpenVINO).
- Khởi động nóng (model nạp sẵn, bỏ ~50 lần chạy đầu), ghim luồng, ghi số luồng.
- Kiểm thử tải dùng **vòng mở** với tốc độ đến cố định (không chỉ 1 / 8 / 32 người dùng vòng kín), trên kho đủ cỡ hoặc có tỉ lệ rõ ràng.
- Báo p50 và p95 với số lần đo; artifact JSON/log commit dưới `docs/benchmarks/` (không chứa nội dung tài liệu). Chạy eval để local ở `eval/runs/` (đã bỏ qua trong `.gitignore`), chỉ bản tóm tắt được commit.
- Không dùng model trọng số ngẫu nhiên cho số chất lượng; số độ trễ từ model ngẫu nhiên chỉ được ghi là "tham khảo", không vào Ledger.

## 7. Ngưỡng chấp nhận (điền ở cuối `M1`, trước vòng tinh chỉnh đầu tiên)

| Cổng | Chỉ số | Ngưỡng | Ghi ngày |
|---|---|---|---|
| `M1` baseline mốc A | Recall@20 trên `dev` | `≥ 0,95` (số đo 0,987) | `2026-12-23` (đặt muộn, sau các vòng tinh chỉnh) |
| `M1` baseline mốc A | p95 mốc A, một máy mục tiêu | `< 400 ms` (mục tiêu, chưa cam kết) | `2026-12-20` |
| `M2` chọn reranker | Mức giảm nDCG@10 tối đa so với reranker lớn nhất | `TBD` | `TBD` |
| `M2` chọn reranker | p95 xếp hạng lại | `≤ 250 ms` | `2026-12-20` |
| `M3` LLM | Faithfulness trên `dev` (câu đã trả lời bám trọn) | `≥ 0,90` (số đo 0,976 trên `dev` với giám khảo chấm lướt, nên là cận trên; 0,81–0,93 ở các mẫu khác) | `2026-12-23` (đặt muộn) |
| `M3` LLM | Tỉ lệ trích dẫn hợp lệ về cú pháp (chỉ dấu trích dẫn, chưa đo đúng nội dung) | `100%` (ép bằng grammar, ADR-009) | `2026-12-20` |
| `M3` LLM | Tỉ lệ câu có trích dẫn đúng (đoạn được trích chứa ý của câu) | `TBD` | `TBD` |
| `M4` bộ đệm | Tỉ lệ trả sai tối đa | `TBD` (gợi ý ≤ 1%) | `TBD` |
| `M4` bộ định tuyến | Tỉ lệ dừng sai tối đa (trong số câu dừng) | `≤ 7%` kèm dừng ≥ 20% (đã đo: 16,5% / 8,2%, không đạt) | `2026-12-23` |

## 8. Quy tắc ghi Ledger

Mỗi dòng trong [STATUS.md §2](../STATUS.md#2-benchmark-ledger-verified-real-measurements) có: chỉ số, split, kết quả, Git SHA, Hardware Profile (với độ trễ), đường dẫn artifact. Không có đủ thì để `TBD`.
