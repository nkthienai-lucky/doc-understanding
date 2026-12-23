# ADR-004 — Tìm kiếm tại chỗ, tối ưu cho CPU; LLM gọi qua API Gateway nội bộ

- **Trạng thái:** Accepted (`2026-12-20`, chủ repo trả lời Q5: tối ưu chạy trên CPU; tài liệu được gửi qua API vì có thể dựng API Gateway nội bộ riêng cho LLM)
- **Ngày:** `2026-12-20`
- **Liên quan:** [R03 — LLM tại chỗ hay qua API](../research/03-CPU-SUB-SECOND-ARCHITECTURE.md#gemini-decision-của-google-và-llm-chạy-tại-chỗ-hay-qua-api), [ADR-005](./ADR-005-permission-scoped-retrieval-and-cache-correctness.md), [ADR-009](./ADR-009-cpu-generation-speculative-decoding-grammar-citations.md), [CONVENTIONS.md §4](../../CONVENTIONS.md#4-kỷ-luật-git-bản-quyền--trung-thực-số-liệu), repo `edge-llm-gateway` của chủ repo

## Bối cảnh
Q5 hỏi "chỉ CPU" là do chi phí hay do quy định, và tài liệu có được gửi ra API không. Chủ repo trả lời (`2026-12-20`): ưu tiên tối ưu chạy trên CPU; trích đoạn tài liệu **được** gửi qua API, vì có thể dựng API Gateway nội bộ riêng cho LLM.

Audit (`2026-12-20`) cho thấy phần đắt nhất là sinh câu trả lời: LLM 1,7B trên CPU tốn khoảng 27 giây-nhân mỗi câu, và ở mức vừa/lớn CPU đắt hơn khoảng 5–15 lần so với vài GPU nhỏ (L4). Tìm kiếm, xếp hạng lại và lọc quyền thì vừa CPU và nằm trên đường tới mốc A. Vì vậy tách hai phần: phần tìm kiếm tối ưu cho CPU và chạy tại chỗ; phần LLM đi qua một cổng API để chọn phần cứng phía sau mà không đổi mã của repo này.

Chủ repo đã có `edge-llm-gateway`: cổng chuẩn OpenAI (`/v1/chat/completions` có SSE), virtual key, giới hạn tốc độ, failover giữa nhiều nhà cung cấp, cờ `X-Data-Privacy: strict` và đo TTFT qua Langfuse/Grafana. Đó là ứng viên đầu tiên cho cổng này. Hai điểm của gateway đó ảnh hưởng tới repo này (đọc từ README và `docs/05-ROUTING-CACHE-AND-FAILOVER.md` của gateway ngày `2026-12-20`):
- Bộ đệm L1 (khớp chính xác) và L2 (ngữ nghĩa) của gateway **không** khóa theo quyền đọc tài liệu, nên nếu dùng chung có thể trả câu trả lời của người này cho người khác (trái [ADR-005](./ADR-005-permission-scoped-retrieval-and-cache-correctness.md)).
- `X-Data-Privacy: strict` chỉ loại Gemini bản miễn phí; các nhà cung cấp ngoài còn lại (Groq, Mistral, SambaNova, OpenRouter…) vẫn nhận trích đoạn. Muốn tài liệu không rời hạ tầng của mình thì gateway phải định tuyến tới backend tự dựng (nhánh `Custom OpenAI` trỏ tới `llama-server`/vLLM riêng).

## Quyết định
1. **Tìm kiếm, xếp hạng lại, lọc quyền, định tuyến câu hỏi và bộ đệm câu trả lời chạy tại chỗ, tối ưu cho CPU** (ADR-001, 002, 005, 007). Mốc A (đoạn trích + trang, p95 `< 0,5 s`) không phụ thuộc mạng ngoài.
2. **LLM viết câu trả lời gọi qua một API Gateway nội bộ** theo chuẩn OpenAI `/v1/chat/completions` có stream SSE. Repo này chỉ có **một** adapter cho chuẩn đó; chọn model và phần cứng phía sau (CPU llama.cpp, GPU, hay nhà cung cấp ngoài) là việc của gateway, không cần đổi mã ở đây.
3. **Ứng viên gateway:** edge-llm-gateway. Khi gọi, adapter bắt buộc:
   - gửi `Cache-Control: no-store` để tắt bộ đệm L1/L2 của gateway; bộ đệm câu trả lời chỉ nằm ở repo này, khóa theo quyền và phiên bản (ADR-005);
   - chỉ gửi các đoạn **đã qua lọc quyền** của người hỏi, kèm mã đoạn để kiểm trích dẫn;
   - lấy địa chỉ và khóa gateway từ biến môi trường (`LLM_GATEWAY_URL`, `LLM_GATEWAY_KEY`), không ghi vào repo;
   - gửi `X-Data-Privacy: strict` cho bộ sưu tập nào chủ repo đánh dấu nhạy cảm, và với bộ sưu tập đó chỉ dùng backend tự dựng của gateway.
4. **Cờ `PRIVACY_MODE`** có hai giá trị (đóng #47 của audit nhất quán):
   - `gateway`: cho phép gửi trích đoạn đã lọc quyền tới gateway đã cấu hình;
   - `strict`: không trích đoạn nào rời máy; trả mốc A (đoạn trích) và, nếu có, LLM tại chỗ trên CPU (ADR-009, vẫn Proposed).
   Mặc định là `strict` khi chưa đặt `LLM_GATEWAY_URL`, để bản chạy thử không vô tình gửi dữ liệu ra ngoài.
5. **Dự phòng:** gateway lỗi hoặc quá thời gian thì vẫn trả mốc A và ghi lỗi `DOC_GEN_` tương ứng; không chặn câu trả lời trích đoạn.
6. **Đo trước khi chốt mốc B:** ở `M3`, đo TTFT p50/p95 qua gateway từ máy chạy repo này, so với LLM tại chỗ trên CPU (ADR-009) trên cùng tập `dev`. Mốc B `< 1 s` ở mốc khởi đầu (Q3) chỉ được ghi vào Benchmark Ledger từ số đo đó.

## Phương án đã cân nhắc
- **LLM tại chỗ trên CPU cho mọi câu (bản Proposed cũ):** không cần mạng, nhưng là khoản chi phí lớn nhất ở mức mở rộng và khó đạt mốc B; giữ làm chế độ `strict` và để ADR-009 quyết bằng số đo.
- **Gọi thẳng API nhà cung cấp, không qua gateway:** ít thành phần hơn, nhưng mỗi nhà cung cấp một adapter, không có failover, giới hạn tốc độ và đo đạc chung với các repo khác.
- **LLM trên GPU riêng gắn chặt với repo này:** nhanh và rẻ ở mức mở rộng, nhưng đặt sau gateway thì có cùng lợi ích mà không ràng buộc repo này vào phần cứng.

## Hệ quả
- **Tích cực:** phần tìm kiếm tối ưu cho CPU, không phụ thuộc mạng; phần LLM đổi phần cứng hoặc model mà không đổi mã; dùng lại cổng, khóa và đo đạc đã có của chủ repo.
- **Đánh đổi:** mốc B phụ thuộc độ trễ mạng tới gateway và backend phía sau; trích đoạn rời máy khi `PRIVACY_MODE=gateway`, và với nhóm nhà cung cấp miễn phí hiện tại của edge-llm-gateway thì đi tới bên thứ ba.
- **Việc kéo theo:** adapter OpenAI và kiểm thử `no-store`/lọc quyền ở `M3`; nếu dùng edge-llm-gateway cho tài liệu nhạy cảm, cần cấu hình backend tự dựng bên gateway (ngoài phạm vi repo này).

## Ngoại lệ đo thử (`2026-12-22`..`2026-12-23`; không đổi trạng thái ADR)
Theo chỉ đạo của chủ repo ("API thì model ngoài cũng được, test thôi"), một số phép đo chất lượng trả lời và ngân hàng câu hỏi đã gọi cổng LLM **bên thứ ba** (`api.cent-ai.dev`, `api.xkiro.com`), không phải cổng nội bộ của ADR này, trái quy tắc "không gọi trực tiếp API nhà cung cấp" của `AGENTS.md`. Phạm vi và điều kiện:
- **Dữ liệu:** chỉ hai văn bản luật công khai (`eval/CORPUS-MANIFEST.md`) và câu hỏi do model soạn; không gửi tài liệu riêng tư.
- **Mục đích:** đo thử độ đúng, faithfulness, từ chối đúng và sinh ngân hàng câu hỏi; không dùng cho sản xuất. Số đo chỉ nói về các model tầng miễn phí đó, không về LLM sản xuất.
- **Khóa:** không bao giờ vào repo hay lịch sử Git; chỉ nằm trong tệp quyền 600 ở thư mục tạm của phiên và xóa sau khi đo (xem `LESSONS.md` §2 ngày `2026-12-22`).
- **Gửi `Cache-Control: no-store`** theo ADR này; ngoại lệ **không** áp dụng cho dữ liệu không công khai và hết hiệu lực khi có cổng nội bộ.
