# Tạo sinh qua API kiểu OpenAI trên CPU 4 vCPU — kiểm đường ống và TTFT (`2026-12-21`)

> **Chỉ kiểm đường ống, không đo chất lượng LLM.** LLM là `qwen3:4b-instruct` chạy cục bộ qua Ollama, đóng vai gateway (`/v1/chat/completions`, ADR-004; dữ liệu không rời máy). Không phải gateway thật, không phải máy mục tiêu. 3 câu hỏi in-scope, mỗi cấu hình một lần, nên không có thống kê; chỉ dùng để hiểu độ lớn và hướng.

## Đường ống đầu-cuối đã chạy được

`POST /v1/answer/stream` (và `/v1/answer`) → truy xuất (mốc A) → prompt có ngữ cảnh làm dữ liệu → SSE từ gateway → kiểm trích dẫn `[N]` → `done`. Đã quan sát: câu trả lời đúng kèm trích dẫn đúng đoạn (Điều 25 cho thời gian thử việc), câu hỏi ngoài phạm vi (thuế thu nhập cá nhân) được **từ chối đúng**, lần gọi đầu khi model nguội trả `502` không lộ chi tiết nhà cung cấp.

## Mốc thời gian thực đo (câu hỏi thử việc/hưu trí/báo trước; 5 đoạn trong prompt)

| Mốc | Giá trị |
|---|---|
| A: `sources` (đoạn trích có dẫn nguồn) | `355–497 ms` |
| B: token đầu tiên của LLM | `34–47 s` |
| C: câu trả lời hoàn chỉnh (~35–40 token) | `41–56 s` |

## TTFT theo số đoạn đưa vào prompt (đã phá bộ nhớ đệm tiền tố bằng tiền tố ngẫu nhiên)

| Số đoạn | TTFT (3 câu) | Trích dẫn/đáp án |
|---|---|---|
| 5 | 30–45 s | 3/3 có đáp án; 1/3 không có `[N]` |
| 3 | 15–22 s | 3/3 có đáp án, đều có `[N]` |
| 2 | 9–15 s | 3/3 có đáp án, đều có `[N]` |
| 1 | 7–8 s | 1/3 trả lời; **2/3 từ chối** (đoạn đầu không đủ) |

**Cảnh báo phương pháp:** lần chạy đầu cho TTFT 0,5–2 s vì Ollama tái dùng bộ nhớ đệm tiền tố prompt giữa các lần gọi giống nhau; số đó **sai** và bị loại. Mọi đo TTFT phải phá bộ nhớ đệm hoặc dùng truy vấn không lặp.

## Kết luận

- TTFT tỉ lệ với số token prompt (chi phí đánh giá prompt trên CPU); ngay một đoạn 512 từ đã mất ~7 s. Mốc B `< 1 s` **không đạt được với LLM chạy trên CPU này**, đúng như [ADR-004](../adr/ADR-004-local-retrieval-optional-api-llm.md) dự đoán; cần gateway có GPU/nhà cung cấp, hoặc model nhỏ hơn với ngữ cảnh rút gọn (chưa thử).
- Số đoạn trong prompt là một núm điều chỉnh: `DOCU_ANSWER_CONTEXTS` (mặc định 5). 2–3 đoạn giữ được đáp án ở mẫu nhỏ này nhưng mẫu 3 câu **không** đủ để chọn giá trị; cần đo trên `dev` thật với faithfulness và tỉ lệ từ chối đúng (M3).
- Chưa đo: chất lượng/faithfulness LLM, gateway thật, đồng thời nhiều người dùng, giải mã suy đoán (ADR-009).

## Chất lượng trả lời với LLM cục bộ (vòng 25)

Dịch vụ của repo (`build_messages` + `parse_answer`, 5 đoạn từ pipeline mặc định, không xếp hạng lại) gọi `qwen3:4b-instruct` qua Ollama trên cùng 4 vCPU, `num_ctx=4096`, `num_predict=200`, không streaming; 8 câu mỗi loại lấy mẫu ngẫu nhiên (hạt 0) từ bộ smoke 112 câu, tổng 40. Chạy hai bước (truy xuất lưu ra tệp, giải phóng bộ nhúng, rồi mới sinh) sau khi lần thử gộp bị OOM (LESSONS); script ngoài repo `gen_step1.py`, `gen_step2.py`.

| Loại | n | truy xuất có đoạn vàng | từ chối | có trích dẫn hợp lệ | độ phủ số liệu | giây mỗi câu |
|---|---|---|---|---|---|---|
| `fact` | 8 | 0,88 | 0,25 | 0,62 | 0,19 | 47 |
| `multi_chunk` | 8 | 1,00 | 0,00 | 0,88 | 0,31 | 66 |
| `rare_keyword` | 8 | 1,00 | 0,00 | 0,88 | 0,20 | 62 |
| `reasoning` | 8 | 0,88 | 0,38 | 0,50 | 0,44 | 56 |
| `out_of_scope` | 8 | — | **1,00** | 0,00 | — | 40 |

- **Không bịa khi ngoài phạm vi:** 8/8 câu ngoài phạm vi từ chối đúng; không có trích dẫn sai chỉ số (0 câu có `[N]` ngoài khoảng).
- **Từ chối thừa:** trong 30 câu trong phạm vi mà truy xuất đã có đoạn vàng, 3 câu (10%) vẫn từ chối; 2/2 câu truy xuất hụt đều từ chối (đúng hành vi). Từ chối thừa tập trung ở `reasoning` (3/8) và `fact` (2/8): mô hình 4B quá thận trọng với câu cần suy luận/diễn đạt lại.
- "Độ phủ số liệu" (tỉ lệ số trong đáp án vàng có trong câu trả lời) chỉ là chỉ báo thô, thấp ở mọi loại vì đáp án vàng thường chứa số điều/khoản mà mô hình không lặp lại; **không thay được người chấm hoặc mô hình chấm độc lập**.
- Độ trễ 38–66 s mỗi câu trên 4 vCPU xác nhận lại: tạo sinh cần cổng LLM thật hoặc GPU; mô hình 4B tại chỗ chỉ để thử.
- Chưa đo: chất lượng bằng người/mô hình chấm độc lập, LLM của cổng nội bộ, ảnh hưởng của xếp hạng lại tới câu trả lời. Số này **không** vào Ledger.

### Vòng 25b — nới prompt để giảm từ chối thừa (kết quả âm)

Thêm vào system prompt: "nếu các đoạn chỉ chứa một phần thông tin, hãy trả lời phần có (kèm trích dẫn) và nêu rõ phần còn thiếu thay vì từ chối toàn bộ; chỉ dùng câu từ chối khi không có đoạn nào liên quan". Chạy lại đúng 13 câu: 5 câu trong phạm vi bị từ chối thừa ở vòng 25 (2 `fact`, 3 `reasoning`) và 8 câu ngoài phạm vi, cùng các đoạn đã truy xuất.

- **5/5 câu vẫn từ chối** (không đổi) và 8/8 câu ngoài phạm vi vẫn từ chối đúng; không câu nào đổi hành vi. Từ chối của `qwen3:4b-instruct` ở các câu này không nhạy với cách diễn đạt; nguyên nhân nằm ở năng lực suy luận của mô hình (hoặc đoạn truy xuất không đủ trực tiếp), không phải ở prompt.
- Giữ nguyên prompt hiện tại (đã được tinh chỉnh ở các vòng trước và có test). Hướng còn lại: mô hình lớn hơn qua cổng nội bộ, hoặc đưa thêm đoạn kề (`rerank_n`/`top_k` lớn hơn) cho câu `reasoning`; chưa đo.
