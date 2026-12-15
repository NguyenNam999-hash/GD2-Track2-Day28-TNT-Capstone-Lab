# Báo cáo nhóm — Trợ lý dữ liệu nội bộ (Day 28)

> Bản nháp theo `REPORT_TEMPLATE.md`. Các mục đo lường/chạy thật được cập nhật sau khi tích hợp đủ service; không điền số liệu chưa đo.

## 1. Tổng quan

Hệ thống triển khai theo `docs/ARCHITECTURE.md`: Postgres (CRM/ERP) -> Debezium/Kafka -> pipeline Bronze/Silver/contract/Gold/publish (Delta trên MinIO, Airflow điều phối) -> Postgres serving; tài liệu chính sách -> LiteLLM alias `embed` -> vLLM embedding -> Qdrant lọc theo vai trò; Agent API (FastAPI + LangChain/LangGraph, checkpoint Postgres, duyệt người) gọi LiteLLM alias `llm` và 3 MCP server (data/knowledge/actions), sandbox-runner, research-agent A2A; quan sát bằng Prometheus/Grafana/Langfuse.

Khác biệt so với đặc tả: _chưa có (cập nhật sau khi chốt cấu hình nhóm)_.

## 2. Môi trường chạy thật

- Máy: _chưa đo — điền sau khi chạy `make up` trên máy tích hợp_.
- RAM/CPU cấp cho Docker: _chưa đo_.
- Hệ điều hành/kiến trúc CPU: _chưa đo_.
- Runtime sandbox: dự kiến `runc` cứng hoá trên macOS/Windows (gVisor `runsc` chỉ chạy Linux); _xác nhận bằng `GET /sandbox/probe` khi chạy thật_.

## 3. Bảng service

_chưa đo — xuất từ `docker compose ps` và `docker stats` tại thời điểm chạy thật._

## 4. Kết quả kiểm thử

_chưa chạy — cần 3 lần `make test` liên tiếp trên máy sạch, ghi số case đạt, thời gian, ID lần chạy. Liên kết log trong `evidence/`._

## 5. Bằng chứng dữ liệu

_chưa chạy — cần log replay, delete, contract fail -> Gold giữ nguyên -> publish lại, lineage; lưu trong `evidence/`._

## 6. An toàn

- Ma trận quyền: _chờ bộ test/ bằng chứng CP4–CP5_.
- Prompt injection: _chờ case 10 và bằng chứng thực tế_.
- Sandbox: cấu hình cứng hoá đã khai báo trong `docker-compose.yml` cho `sandbox-runner`; thử nghiệm thực tế _chưa chạy_.
- Rủi ro còn lại: `sandbox-runner` mount `/var/run/docker.sock` (chỉ chấp nhận cho lab đơn người dùng; người gọi không chọn image/mount/mạng); macOS/Windows không có gVisor.

## 7. Quan sát

- Prometheus: cấu hình 10 target (`observability/prometheus/prometheus.yml`), rule SLO trong `observability/prometheus/alerts.yaml`.
- Grafana: dashboard `Day28 Overview` 14 panel (`observability/grafana/dashboards/day28-overview.json`), datasource Prometheus provisioning qua file.
- Langfuse: `langfuse-web`/`langfuse-worker` + ClickHouse + Redis + MinIO bucket `langfuse`.
- Alert đã thử kích hoạt: _chưa chạy thực tế_.
- Số target up/ảnh Grafana/trace: _bổ sung bằng bằng chứng thật sau tích hợp_.

## 8. Chi phí LLM

_chưa đo — điền tổng chi phí thực tế sau các lần chạy agent._

## 9. Lỗi thật đã gặp và cách sửa

_cập nhật ít nhất 5 lỗi thực tế kèm nguyên nhân gốc._

## 10. Hạn chế chưa làm / chưa kiểm chứng

- Chưa chạy toàn stack end-to-end vì mã các service tự build (`pipeline`, MCP servers, `research-agent`, `sandbox-runner`, `agent-api`), DAG Airflow, init SQL Postgres và data contract thuộc phần việc đang được các thành viên khác triển khai.
- `.llm.env` với key thật do nhóm tự chuẩn bị, không lưu trong repo.

## 11. Đóng góp từng thành viên

_khớp lịch sử git — cập nhật trước khi nộp._
