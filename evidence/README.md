# Bằng chứng nộp bài

Chỉ lưu log/đầu ra **thật** từ hệ đang chạy; không chứa secret (`.env`, `.llm.env`, token, API key). Che thông tin nhạy cảm trong ảnh Grafana/trace Langfuse.

| File gợi ý | Nội dung |
|---|---|
| `cp1-core.txt` | Kết quả kiểm tra Postgres/pgvector, MinIO 3 bucket, Qdrant từ chối thiếu `api-key`, LiteLLM liveliness/chat/embed 384 chiều/spend, `/metrics/` |
| `cp2-cdc.txt` | Bộ sinh dữ liệu xác định (checksum 2 lần), connector `RUNNING`, topic `vin.*`, snapshot, thử sửa `credit_vnd` |
| `cp3-lakehouse.txt` | Đổi nguồn -> Gold tăng version -> `/facts` đổi; contract fail 422 -> quarantine, Gold giữ nguyên; xóa khách; replay bronze không trùng; tìm kiếm Qdrant |
| `cp4-gateway-mcp-a2a.txt` | `tools/list` đủ công cụ, viewer bị từ chối ở backend + MCP trực tiếp, idempotent `create_credit_request`, agent card công khai |
| `cp5-agent.txt` | 10 case chấp nhận chạy thủ công/lần đầu, restart `agent-api` vẫn nhớ hội thoại, sandbox chặn mạng |
| `cp6-observability.txt` | Prometheus 10/10 target up, rule SLO nạp, Grafana >= 12 panel có dữ liệu, Langfuse có trace `agent-chat` + span tool, tắt/bật pipeline thử alert |
| `cp7-make-test-1..3.txt` | Log 3 lần chạy `make up && make test` liên tiếp trên máy sạch kèm thời điểm |
| `grafana-*.png`, `langfuse-*.png` | Ảnh dashboard/trace đã che thông tin nhạy cảm |

Ghi chú: các file trên sẽ được tạo sau khi tích hợp đủ service; repo không chứa bằng chứng giả.
