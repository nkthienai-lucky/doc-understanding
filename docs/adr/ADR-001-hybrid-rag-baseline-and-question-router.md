# ADR-001 — RAG lai cải tiến làm nền, thêm bộ định tuyến theo loại câu hỏi

- **Trạng thái:** Accepted (`2026-12-20`, chủ repo duyệt)
- **Ngày:** `2026-12-20`
- **Liên quan:** [R01](../research/01-RAG-VS-ALTERNATIVES.md), [R02](../research/02-RAG-IMPROVEMENT-PAPERS.md), [02 — Kiến trúc](../02-ARCHITECTURE.md)

## Bối cảnh
Dự án cần đọc hiểu tài liệu (chủ yếu PDF, tiếng Việt). Có ý kiến cho rằng "RAG không hiểu thế giới" và nên dùng hướng khác. R01 so tám hướng: RAG cơ bản, RAG cải tiến, đọc theo mục lục bằng agent, ngữ cảnh dài, GraphRAG, bộ nhớ kiểu HippoRAG 2, fine-tune, world model (JEPA).

## Quyết định
1. Nền tảng là **RAG lai cải tiến**: BM25 + vector, gộp RRF, gắn tiêu đề mục vào đoạn, xếp hạng lại.
2. Có **bộ định tuyến theo loại câu hỏi**: câu tra cứu dùng RAG lai; câu tổng hợp/nhiều bước dùng agent đọc theo cây mục lục **chỉ ở nhịp hai** (xem ADR-002; chưa có milestone và ngân sách độ trễ cho đường này). Nạp thẳng cả kho vào ngữ cảnh **không** dùng trên đường hỏi CPU (sửa sau audit 2026-12-20: không vừa ngân sách mốc B).
3. **Không** dùng world model; **không** fine-tune để nạp kiến thức; **chỉ** thêm GraphRAG (ưu tiên LinearRAG, giá rẻ) khi bộ đánh giá cho thấy câu nhiều bước còn yếu.

## Phương án đã cân nhắc
- **World model (JEPA / AMI Labs):** hướng cho video, robot, vật lý; chưa có sản phẩm hay kết quả cho văn bản.
- **Chỉ ngữ cảnh dài:** chất lượng giảm khi đầu vào dài, chi phí mỗi câu cao, không vừa CPU dưới 1 giây.
- **GraphRAG từ đầu:** dựng đồ thị tốn kém, thua RAG ở câu một bước và câu chi tiết trong GraphRAG-Bench.
- **Fine-tune:** học dữ kiện mới kém hơn RAG, phải huấn luyện lại khi tài liệu đổi, không trích dẫn được.

## Hệ quả
- **Tích cực:** dựa trên hướng chín nhất, có bằng chứng độc lập (ViDoRe V3, LIMIT, UniDoc-Bench) ủng hộ thiết kế lai và bước xếp hạng lại.
- **Đánh đổi:** vẫn dựa trên đoạn cắt; câu tổng hợp toàn tài liệu cần đường riêng (agent hoặc cặp soạn sẵn), chậm hơn mốc A.
