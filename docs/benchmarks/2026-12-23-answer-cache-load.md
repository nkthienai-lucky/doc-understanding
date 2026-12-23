# Tải đường trả lời có bộ đệm (issue #61)

Công cụ `bench/answer_load.py`: dịch vụ tổng hợp nhỏ trong tiến trình (uvicorn trên loopback, 3 đoạn giả, bộ nhúng giả) với **bộ sinh giả có độ trễ cố định 300 ms** (không gọi mạng), 200 yêu cầu mỗi điểm đo, mỗi điểm một dịch vụ mới (bộ đệm rỗng, `DOCU_ANSWER_CACHE_SIZE` 1024). Máy: VM 4 vCPU `Intel Xeon @ 2,80 GHz` không AMX, dùng chung. Lệnh: `PYTHONPATH=src:. python3 -m bench.answer_load --out DIR --requests 200 --concurrency 4 16 --delay-ms 300 --repeat-ratios 0 0.5 0.9 --cache-size 1024`. Git SHA `c9f53c8` (công cụ); `answer_load.json` sha256 `aadaf07a215c…` (ngoài repo, tạm thời).

| Đồng thời | Tỉ lệ câu hỏi lặp | QPS | p50 | p95 | Tỉ lệ trúng bộ đệm |
|---|---|---|---|---|---|
| 4 | 0% | 12,9 | 309 ms | 312 ms | 0% |
| 4 | 50% | 23,1 | 304 ms | 310 ms | 45,5% |
| 4 | 90% | **53,7** | **9 ms** | 312 ms | 78,5% |
| 16 | 0% | 48,1 | 314 ms | 356 ms | 0% |
| 16 | 50% | 73,9 | 306 ms | 357 ms | 37,0% |
| 16 | 90% | **95,1** | **45 ms** | 347 ms | 57,0% |

- Không có lỗi ở mọi điểm đo. Khi lặp 90%, QPS tăng 4,2 lần ở 4 luồng (12,9 → 53,7) và 2,0 lần ở 16 luồng (48,1 → 95,1), p50 giảm từ ~310 ms xuống 9–45 ms.
- Tỉ lệ trúng thực tế thấp hơn tỉ lệ lặp khi chạy đồng thời: câu hỏi lặp gửi khi bản đầu còn đang sinh đều trượt bộ đệm (chưa có gộp yêu cầu trùng đang chạy, "single-flight"). Với một luồng, tỉ lệ trúng khớp đúng tỉ lệ lặp (có test).
- p95 gần như không đổi vì vẫn có yêu cầu trượt bộ đệm phải đợi bộ sinh: bộ đệm cải thiện thông lượng và p50, không cải thiện đuôi.
- **Giới hạn:** đây là đo **công cụ** với bộ sinh giả; không phải độ trễ của LLM thật, và không đo trên máy mục tiêu. Số này không thay thế phép đo M5 trên dịch vụ thật.
- Ghi chú an toàn (có test): phạm vi quyền khác nhau không dùng chung mục bộ đệm (`tests/test_service.py`).
