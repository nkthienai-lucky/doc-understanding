# Manifest bộ tài liệu M1

Chỉ ghi metadata và SHA-256; **không commit PDF** (AGENTS.md). Tải lại từ nguồn bên dưới rồi so SHA-256 trước khi đo.

| Tên file | Văn bản | Nguồn (Công báo Chính phủ, bản chính thức) | Số trang | SHA-256 |
|---|---|---|---|---|
| `45-2019-QH14.pdf` | Bộ luật Lao động `45/2019/QH14` (Công báo số 993 + 994) | https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2019/11/30232/29070-1-2019993-99445-2019-qh14.pdf | 94 | `3c865f3d92ba23604e316360b902297ddbc0d1c394d3c08a466029a9d43b5b6c` |
| `41-2024-QH15.pdf` | Luật Bảo hiểm xã hội `41/2024/QH15` (Công báo số 987 + 988) | https://congbaocdn.chinhphu.vn/CongBaoCP/VanBan/2024/6/42576/51466-1-2024987-98841-2024-qh15.pdf | 88 | `d46db2fcf0a62e8d788f99612071c881bbba0e00ec1992691f615fd1832ce8e8` |

- Ngày tải: `2026-12-20`. Trang gốc: [45/2019](https://congbao.chinhphu.vn/tai-ve-van-ban-so-45-2019-qh14-30232-29070?format=pdf), [41/2024](https://congbao.chinhphu.vn/van-ban/luat-so-41-2024-qh15-42576.htm).
- Có lớp chữ; `check_diacritics`: tỉ lệ âm tiết hợp lệ `0.990` (cả hai), đạt.
- Đây là **văn bản ban hành gốc**, không phải bản hợp nhất; các luật sửa đổi sau đó (ví dụ `113/2025/QH15`) không có trong kho. Câu hỏi `dev` phải dựa trên đúng nội dung hai file này.

## Tài liệu nhiễu (chỉ để đo độ bền khi kho lớn hơn, không có câu hỏi)

| Tên file | Văn bản | Nguồn | Số trang | SHA-256 |
|---|---|---|---|---|
| `ldn.pdf` (cục bộ) | Công báo số 1105–1106 (có Luật `76/2025/QH15` sửa đổi Luật Doanh nghiệp) | https://congbaocdn.chinhphu.vn/CongBaoCP/CongBao/2025/8/45864/58268-1-1105-1106.pdf | 96 | `11c0ff2d6dae76644f90df7ab7d5a6e739bd7c1a8689f01616c348c824fb2d33` |

- Ngày tải: `2026-12-22`. Không commit PDF. Dùng ở vòng 29 của [benchmark xếp hạng lại](../docs/benchmarks/2026-12-21-m1-rerank-experiments.md).

- Bộ `dev` (150 câu) và `held_out` (100 câu) trong [eval/](./README.md) chỉ hỏi về hai văn bản ở bảng trên (ADR-010); tài liệu nhiễu ở mục dưới không có câu hỏi.
