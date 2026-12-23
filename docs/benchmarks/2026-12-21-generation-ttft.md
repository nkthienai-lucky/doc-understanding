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

### Vòng 25c — chấm độc lập bằng mô hình Claude (thay chỉ báo số liệu thô)

40 câu trả lời của vòng 25 được một subagent Claude (`sonnet`, không thấy ngữ cảnh truy xuất, chỉ thấy câu hỏi, đáp án vàng và câu trả lời) chấm theo thang `correct / partial / wrong / abstain_ok / abstain_wrong`. Dữ liệu là văn bản luật công khai và câu hỏi do model soạn, thuộc ngoại lệ thí điểm đã được chủ repo chấp thuận (ADR-006); sản xuất phải đi qua cổng nội bộ. Một giám khảo, không có kiểm tra đồng thuận giữa người chấm; câu trả lời bị cắt ở 300 ký tự và không bị phạt phần cắt.

| Loại | correct | partial | wrong | abstain_ok | abstain_wrong |
|---|---|---|---|---|---|
| `fact` (8) | 5 | 0 | 1 | 0 | 2 |
| `multi_chunk` (8) | 5 | 1 | 2 | 0 | 0 |
| `rare_keyword` (8) | 8 | 0 | 0 | 0 | 0 |
| `reasoning` (8) | 5 | 0 | 0 | 0 | 3 |
| `out_of_scope` (8) | 0 | 0 | 0 | 8 | 0 |
| **Tổng (40)** | **23** | **1** | **3** | **8** | **5** |

- Trong 32 câu có đáp án trong văn bản: **72% đúng** (23/32), 3% đúng một phần, **9% sai** (3/32), **16% từ chối thừa** (5/32); 8/8 câu ngoài phạm vi từ chối đúng. Số từ chối thừa trùng với vòng 25 (5 câu, trong đó 2 do truy xuất hụt).
- Ba câu sai: `smoke-bhxh2-02` (nêu 60 ngày kể từ ngày sinh con, đáp án vàng là 45 ngày kể từ khi hết nghỉ thai sản; mô hình trích Điều 97 trong khi đáp án vàng nêu Điều 62; **đã đối chiếu với văn bản gốc**: Điều 62 áp dụng cho người tham gia BHXH bắt buộc nộp hồ sơ qua người sử dụng lao động (45 ngày sau khi hết nghỉ thai sản), còn Điều 97 là trợ cấp thai sản của người tham gia BHXH tự nguyện (60 ngày kể từ ngày sinh con); câu hỏi nói "nộp cho công ty" nên đáp án vàng đúng và mô hình dùng nhầm điều của nhóm tự nguyện), `smoke-bhxh3-10` (lẫn điều kiện trợ cấp mai táng với trợ cấp tuất một lần), `smoke-blld2-11` (xếp em 14 tuổi vào nhóm 15–18 tuổi). **Cả ba đáp án vàng đã được đối chiếu với văn bản gốc và đúng** (`smoke-bhxh3-10`: Điều 109 khoản 1 điểm a quy định trợ cấp mai táng cho người có từ đủ 60 tháng đóng, Điều 111 khoản 1 điểm c quy định từ đủ 12 tháng đóng bắt buộc cho người vừa có thời gian đóng bắt buộc vừa tự nguyện; `smoke-blld2-11`: Điều 143 khoản 3 cho người từ đủ 13 đến chưa đủ 15 tuổi chỉ làm việc nhẹ theo danh mục, Điều 146 khoản 1 giới hạn 04 giờ/ngày và 20 giờ/tuần cho người chưa đủ 15 tuổi). Cả ba đều **có** đoạn vàng trong ngữ cảnh: sai do mô hình 4B suy luận/đọc nhầm, không phải do truy xuất.
- Chất lượng đo đúng bằng số lượng nhỏ (n = 40, 8 mỗi loại), một mô hình 4B tại chỗ và một người chấm; chỉ để định hướng, không vào Ledger. Muốn kết luận cần người chấm thật hoặc LLM nội bộ lớn hơn và bộ `dev` thật.

### Vòng 25d — số đoạn đưa vào prompt (`top_k` ngữ cảnh) không sửa lỗi của mô hình 4B

Chạy lại đúng 8 câu bị chấm `wrong` hoặc `abstain_wrong` ở vòng 25c (5 từ chối thừa + 3 sai) với 3 và 8 đoạn ngữ cảnh thay vì 5 (`num_ctx` 8192 khi 8 đoạn, 4096 khi 3 đoạn; cùng prompt và mô hình `qwen3:4b-instruct`).

| Số đoạn | trả lời (không từ chối) | từ chối | đoạn vàng có trong ngữ cảnh | giây mỗi câu |
|---|---|---|---|---|
| 5 (vòng 25) | 3 (cả ba sai) | 5 | 6/8 | 40–66 |
| 3 | 3 | 5 | 5/8 | 12–46 |
| 8 | 2 | 6 | 6/8 | 60–119 |

- Với 3 đoạn: `smoke-bhxh2-02` vẫn sai (60 ngày theo Điều 97), `smoke-bhxh3-10` vẫn sai (12 tháng cho nhóm tự nguyện); `smoke-blld3-06` chuyển từ từ chối sang trả lời mở đầu đúng (55 tuổi 04 tháng, mỗi năm thêm 04 tháng) nhưng câu trả lời bị cắt trước khi đến kết luận 56 tuổi nên chưa chấm được. Với 8 đoạn: vẫn từ chối 6/8, trả lời 2 câu (`bhxh2-02` vẫn sai và `blld3-06` lạc sang lộ trình đến 60 tuổi vào 2035); hai câu `smoke-bhxh3-01`, `smoke-bhxh3-06` từ chối vì đoạn vàng không có trong 8 đoạn đầu (truy xuất hụt).
- Kết luận: tăng hay giảm số đoạn **không sửa** từ chối thừa hay trả lời sai của mô hình 4B (n = 8, nhiều câu bị cắt ở 200 token); giữ `DOCU_ANSWER_CONTEXTS` mặc định 5. Điểm nghẽn là năng lực suy luận của mô hình nhỏ và độ trễ (giây mỗi câu tăng gần tuyến tính theo số đoạn); chỉ cổng LLM mạnh hơn mới có thể cải thiện.

### Vòng 25e — mô hình lớn hơn tại chỗ (`qwen3:8b`) trên các câu khó của 4B

Cùng 8 câu bị chấm `wrong` hoặc `abstain_wrong` ở vòng 25c, cùng 5 đoạn ngữ cảnh, `num_ctx` 4096, `think: false`, `num_predict` 200, `qwen3:8b` (5,2 GB) qua Ollama trên 4 vCPU; chấm bởi cùng cách (một subagent Claude `sonnet`, 8 mục).

| Mô hình | correct | partial | wrong | abstain_wrong | giây mỗi câu |
|---|---|---|---|---|---|
| `qwen3:4b-instruct` (vòng 25c) | 0 | 0 | 3 | 5 | 40–66 |
| `qwen3:8b` | 2 | 1 | 4 | 1 | 49–115 |

- 8B giảm mạnh từ chối thừa (5 → 1 trên 8 câu) và đúng được 2 câu (`smoke-bhxh2-02`: 45 ngày, đúng Điều 62; `smoke-bhxh3-01`: 15 năm, dù đoạn vàng không nằm trong 5 đoạn, nên có thể từ kiến thức nền, không hẳn từ ngữ cảnh), nhưng phần còn lại **bịa hoặc đảo ngược chi tiết** thay vì từ chối: `smoke-bhxh3-10` đảo hai điều kiện (12 và 60 tháng), `smoke-blld3-06` dùng số của lao động nam (60 tuổi 03 tháng) cho lao động nữ, `smoke-bhxh2-06` tính 2,75 năm × 2% (không đúng cách làm tròn của Điều 66).
- Giải thích thận trọng: mẫu là các câu 4B vốn làm sai (chọn theo kết quả của 4B, nên 8B có lợi thế hồi quy về trung bình trên tập này); n = 8; một giám khảo. Không kết luận được chất lượng tổng thể của 8B. Điều đo được: **mô hình lớn hơn đổi từ chối thừa thành trả lời cả đúng lẫn sai**, độ trễ gần gấp đôi (~1–2 phút mỗi câu trên 4 vCPU, không dùng được cho mốc A/B), và giám sát trích dẫn/kiểm chứng đáp án vẫn cần (hạn chế của ADR-004: trả lời phải có trích dẫn kiểm chứng được, từ chối đúng cách khi thiếu).
- Hệ quả: chọn mô hình cho cổng nội bộ phải đo trên `dev` set thật với cả lỗi bịa và từ chối thừa; không chọn chỉ theo số tham số.

### Vòng 33 — chất lượng trả lời trên bộ `dev` mới (`bench.answer_eval`)

Lần đo đầu tiên bằng công cụ trong repo (`bench/answer_eval.py`) trên `eval/dev/questions.jsonl` ([ADR-010](../adr/ADR-010-bo-dev-held-out-do-subagent-soan.md)): 10 câu đầu tiên của mỗi loại (50 câu), 5 đoạn ngữ cảnh từ pipeline mặc định, `qwen3:4b-instruct` qua Ollama (`num_ctx` 4096, `num_predict` 200), VM 4 vCPU không AMX, `main` tại `f745963`. Chấm đúng/sai bằng một subagent Claude, chỉ dựa vào đáp án vàng và câu trả lời (không tra lại điều luật).

| Loại | đúng | một phần | sai | từ chối thừa | từ chối đúng |
|---|---|---|---|---|---|
| `fact` (10) | 8 | 0 | 0 | 2 | — |
| `rare_keyword` (10) | 8 | 0 | 0 | 2 | — |
| `reasoning` (10) | 7 | 1 | 2 | 0 | — |
| `multi_chunk` (10) | 7 | 3 | 0 | 0 | — |
| `out_of_scope` (10) | — | — | — | — | 10 |
| **Tổng** | **30** | **4** | **2** | **4** | **10** |

- Tóm tắt tự động của công cụ: từ chối thừa 10% (4/40 câu trong phạm vi), từ chối đúng 100% (10/10), 78% câu trả lời có trích dẫn hợp lệ, 0 trích dẫn sai chỉ số. Độ trễ trung bình 167 s mỗi câu (128–202 s theo loại, lớn nhất 255 s).
- Hai câu sai đều là `reasoning` (`dev-bh-reas-08` thiếu một nửa hệ số khi sinh đôi; `dev-bh-reas-12` áp sai mốc năm). Bốn câu từ chối thừa đều thuộc Luật BHXH. So với vòng 25 (bộ `smoke`: từ chối thừa 10% ở câu có đoạn vàng, từ chối đúng 8/8), kết quả cùng cỡ: mô hình 4B tại chỗ cho câu đúng ~75% và nhiều lỗi tính toán.
- Giới hạn: lấy 10 câu đầu mỗi loại (không ngẫu nhiên), n = 40 trong phạm vi và 10 ngoài phạm vi (khoảng tin cậy rộng), một giám khảo cùng họ mô hình với người soạn câu hỏi, giám khảo không tra lại điều luật, câu trả lời bị cắt ở 200 token và 300 ký tự khi chấm. Độ trễ ~2–4 phút mỗi câu trên CPU không AMX là chậm hơn nhiều so với máy AMX (~1 phút); mô hình 4B tại chỗ chỉ để thử, không dùng sản xuất.

### Vòng 33b — faithfulness của 50 câu trả lời `dev`

Cùng 50 câu trả lời của vòng 33. Ngữ cảnh mà mô hình đã nhận (5 đoạn của pipeline mặc định) được tính lại bằng cùng cấu hình (truy xuất xác định; `answer_eval` chưa lưu ngữ cảnh khi chạy, nay đã lưu, PR #40). Một subagent Claude chỉ dựa vào ngữ cảnh, tách các khẳng định thực chất của mỗi câu trả lời và kiểm có được ngữ cảnh hỗ trợ không (không xét đúng sự thật).

| Phán quyết | số câu | trong 36 câu trả lời |
|---|---|---|
| bám trọn (`faithful`) | 29 | 81% |
| bám một phần (`partial`) | 6 | 17% |
| không bám (`unfaithful`) | 1 | 3% |
| từ chối, không chấm (`n/a`) | 14 | — |

- Câu không bám: `dev-bh-reas-12` (nói 08 năm cuối, trong khi ngữ cảnh quy định bình quân 10 năm cuối với người bắt đầu tham gia 2007–2015) — cũng là câu bị chấm **sai** ở vòng 33.
- Năm trong sáu câu "một phần" đưa thêm điều kiện hoặc con số không có trong 5 đoạn (ví dụ yêu cầu bản sao phải công chứng, tuổi nghỉ hưu, thời hạn 20 ngày lấy từ điều khác), tức mô hình thêm từ kiến thức nền hoặc lẫn điều; một câu (`dev-bh-reas-08`) kết luận 2 lần mức tham chiếu cho sinh đôi trong khi Điều 58 là 2 lần cho **mỗi** con.
- Giới hạn: n = 36, một giám khảo cùng họ mô hình với mô hình viết câu hỏi, câu trả lời bị cắt ở `num_predict` 200 nên giám khảo chỉ chấm phần hiển thị; faithfulness không phải đúng sự thật (xem độ đúng ở vòng 33: 75% đúng).

### Vòng 34 — `qwen3.8-omni-flash:free` (cổng ngoài, đo thử) so với `qwen3:4b-instruct` tại chỗ trên 50 câu `dev`

Cùng 50 câu, cùng 5 đoạn ngữ cảnh, cùng lời nhắc; chỉ đổi bộ sinh: `qwen/qwen3.8-omni-flash:free` qua `https://api.xkiro.com/v1` (khóa do chủ repo cung cấp, bộ chuyển tiếp của repo, https, `Cache-Control: no-store`). **Ngoại lệ đo thử có chủ đích:** `AGENTS.md` yêu cầu chỉ gọi LLM qua cổng nội bộ (ADR-004); chủ repo chỉ đạo dùng cổng này, và dữ liệu gửi đi chỉ là câu hỏi do model soạn cùng đoạn trích của hai văn bản luật công khai. Không dùng cho tài liệu riêng tư. Chấm đúng/sai và faithfulness bằng subagent Claude như vòng 33/33b.

| Chỉ số (50 câu) | `qwen3.8-omni-flash:free` | `qwen3:4b-instruct` (vòng 33) |
|---|---|---|
| đúng (40 câu trong phạm vi) | 32 (80%) | 30 (75%) |
| một phần | 4 (10%) | 4 (10%) |
| sai | 2 (5%) | 2 (5%) |
| từ chối thừa | 2 (5%) | 4 (10%) |
| từ chối đúng (10 câu ngoài phạm vi) | 10/10 | 10/10 |
| faithfulness: bám trọn / một phần / không bám (trên câu đã trả lời) | 34/38, 2/38, 2/38 (89% / 5% / 5%) | 29/36, 6/36, 1/36 (81% / 17% / 3%) |
| câu trả lời có trích dẫn; trích dẫn sai chỉ số | 100%; 1 | 78%; 0 |
| thời gian mỗi câu | **~5–7 s** | ~167 s |

- Chênh lệch chất lượng **nhỏ và nằm trong sai số** (n = 40, một giám khảo): 32 so với 30 câu đúng. Điểm khác biệt rõ là thời gian (khoảng 25–30 lần nhanh hơn) và tỉ lệ từ chối thừa.
- Hai câu sai đều thuộc `reasoning` (`dev-bh-reas-04` xếp nghỉ ốm thông thường vào khoản sai và áp 50% thay vì 75%; `dev-bh-reas-05` nêu 100% thay vì 65%), cũng là hai câu không bám ngữ cảnh. Câu `multi_chunk` có 4 câu "một phần".
- Giới hạn: không dùng được cho tài liệu riêng tư; mô hình tầng miễn phí của bên thứ ba, không cam kết dịch vụ; phiên bản mô hình có thể đổi; giám khảo cùng họ mô hình; câu trả lời bị cắt ở 200 token; mẫu 10 câu đầu mỗi loại không ngẫu nhiên.

### Vòng 34b — mẫu lớn hơn: 102 câu trong phạm vi với `qwen3.8-omni-flash:free`

Lần chạy đủ 150 câu `dev` với cùng cấu hình vòng 34 dừng ở câu 102 vì hết hạn mức token miễn phí trong ngày (HTTP 429, `free_token_quota_exceeded`); `answer_eval` chưa có chế độ chạy tiếp nên không có `summary.json`. 102 dòng đã ghi được chấm như trước (hai subagent Claude: độ đúng so với đáp án vàng, faithfulness so với ngữ cảnh). Mẫu này **không phân tầng**: là 102 câu đầu theo thứ tự tệp, gồm `fact` 40, `rare_keyword` 25, `reasoning` 30, `multi_chunk` 7, **không có câu ngoài phạm vi**.

| Chỉ số (102 câu trong phạm vi) | kết quả |
|---|---|
| đúng | **89 (87%)** |
| một phần | 6 (6%) |
| sai | 5 (5%) |
| từ chối thừa | 2 (2%) |
| faithfulness trên 101 câu đã trả lời: bám trọn / một phần / không bám | 94 (93%) / 4 / 3 |

Theo loại: `fact` đúng 37/40, `rare_keyword` 23/25, `reasoning` 23/30 (4 sai, 3 một phần), `multi_chunk` 6/7.

- Điểm yếu vẫn là suy luận có tính toán: 4 trong 5 câu sai thuộc `reasoning` (`dev-bh-reas-04` dùng 50% thay vì 75%, `-05` nêu 100% thay vì 65%, `-08` bỏ qua sinh đôi, `-13` lệch 45,5 so với 46 tháng); câu sai còn lại là `dev-ld-rare-01`. Ba câu không bám ngữ cảnh là `dev-bh-reas-04`, `-05`, `-13`. Hai câu từ chối thừa (`dev-bh-fact-10`, `dev-bh-rare-05`) trùng với mẫu 50 câu.
- Giới hạn: một giám khảo; mẫu không ngẫu nhiên và thiếu hầu hết `multi_chunk` và toàn bộ câu ngoài phạm vi (số từ chối đúng giữ theo vòng 34: 10/10 trên 10 câu); câu trả lời bị cắt ở 200 token; bộ do model soạn (ADR-010). Số 87% cao hơn 80% ở vòng 34 vì mẫu này nhiều câu `fact` hơn (40/102 so với 10/40), không phải mô hình tốt hơn.

### Vòng 35 — `subq-savant-1.4:free` trên đủ 150 câu `dev` (cổng ngoài, đo thử)

Lần đầu có đủ **150 câu `dev`** (`fact` 40, `rare_keyword` 25, `reasoning` 30, `multi_chunk` 30, `out_of_scope` 25), cùng 5 đoạn ngữ cảnh và lời nhắc như các vòng trước, bộ sinh `subq-savant-1.4:free` qua `https://api.cent-ai.dev/v1` (khóa do chủ repo cung cấp; bộ chuyển tiếp của repo, https, `Cache-Control: no-store`; cùng ngoại lệ đo thử so với `AGENTS.md`/ADR-004 như vòng 34, chỉ dữ liệu công khai). Đây là **model suy luận**: ở giới hạn mặc định 256 token nó dùng hết cho phần suy luận và trả nội dung rỗng (`finish_reason: length`), nên chạy với `--max-tokens 2000` (`bench.answer_eval`, PR #55). Chấm bằng hai subagent Claude như vòng 33/34.

| Chỉ số | kết quả |
|---|---|
| đúng (125 câu trong phạm vi) | **112 (89,6%)** |
| một phần / sai / từ chối thừa | 8 (6,4%) / 1 (0,8%) / 4 (3,2%) |
| từ chối đúng (25 câu ngoài phạm vi) | tự động theo dấu hiệu từ chối: 23/25 (92%); giám khảo: 25/25 (một câu, `dev-oos-03`, nêu số liệu BHXH rồi nói tài liệu không có mức đóng BHYT, được chấm `abstain_ok`) |
| faithfulness (123 câu đã trả lời) | bám trọn **120 (97,6%)**, một phần 3, không bám **0** |
| câu trả lời có trích dẫn; trích dẫn sai chỉ số | 100%; 0 |
| thời gian mỗi câu (trung bình theo loại) | ~4–17 s (trung bình ~9,5 s) |

Theo loại: `fact` đúng 39/40, `rare_keyword` 22/25 (3 từ chối thừa), `reasoning` 28/30 (1 sai: `dev-bh-reas-05`, nêu 100% thay vì 65%; 1 một phần), `multi_chunk` 23/30 (7 một phần, thường đúng một ý và nói "tài liệu không đủ thông tin" cho ý còn lại).

- So với `qwen3.8-omni-flash:free` (vòng 34b, 102 câu đầu không phân tầng, đúng 87%, faithfulness bám trọn 93%, 5 sai): `subq-savant-1.4:free` trên mẫu đủ và phân tầng cho đúng 89,6%, **chỉ 1 câu sai** và không câu nào không bám ngữ cảnh. Hai mẫu khác nhau (không so ghép cặp được) nên chênh lệch chỉ là gợi ý. Điểm yếu còn lại của model này là `multi_chunk` (nửa ý) và từ chối thừa ở Luật BHXH.
- Giới hạn: **giám khảo faithfulness không đọc toàn bộ `contexts` của 150 mục (~1 MB): chỉ đọc các câu khớp nhất và tra bằng `grep`; vài khẳng định phụ (chủ yếu ở `dev-ld-multi-*`) không tra riêng được và được tính là bám, nên 97,6% có thể là cận trên và chặt hơn vòng 34/34b (đọc đủ)**; một giám khảo cùng họ mô hình với người soạn câu hỏi; bộ do model soạn (ADR-010); model tầng miễn phí của bên thứ ba, không cam kết dịch vụ, không dùng cho tài liệu riêng tư; một lần chạy.
