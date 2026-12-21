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

## Chất lượng trả lời với LLM cục bộ (vòng 25, **một phần**)

Dịch vụ của repo (`build_messages` + `parse_answer`, 5 đoạn từ pipeline mặc định) gọi `qwen3:4b-instruct` qua Ollama trên cùng 4 vCPU, `num_ctx=4096`, `num_predict=200`; lấy mẫu 8 câu mỗi loại từ bộ smoke 112 câu (script ngoài repo `gen_eval.py`). Lần chạy **bị OOM sau 21/40 câu** (nhúng + mô hình 4B + Ollama cùng một giới hạn bộ nhớ 15 GB), nên chỉ có 3 trong 5 loại và số mẫu nhỏ: chỉ để định hướng, không kết luận.

| Loại | n | từ chối trả lời | có trích dẫn hợp lệ | độ phủ số liệu của đáp án vàng | giây mỗi câu |
|---|---|---|---|---|---|
| `fact` | 8 | 0,25 | 0,62 | 0,19 | 53 |
| `multi_chunk` | 8 | 0,00 | 0,88 | 0,31 | 65 |
| `out_of_scope` | 5 | **1,00** | 0,00 | — | 38 |

- Câu ngoài phạm vi: 5/5 từ chối đúng (không bịa). Câu trong phạm vi: có trích dẫn hợp lệ ở 62–88%; 2/8 câu `fact` từ chối dù đã truy xuất (cần xem ngưỡng prompt). "Độ phủ số liệu" chỉ là chỉ báo thô (tỉ lệ số trong đáp án vàng xuất hiện trong câu trả lời); không thay được người chấm hoặc mô hình chấm.
- Độ trễ 38–65 s mỗi câu (không streaming) trên 4 vCPU xác nhận lại: tạo sinh cần cổng LLM thật hoặc GPU; mô hình 4B tại chỗ chỉ dùng để thử.
- Chưa đo: hai loại còn lại (`rare_keyword`, `reasoning`), chất lượng bằng người/mô hình chấm độc lập, LLM của cổng nội bộ. Số này **không** vào Ledger.
