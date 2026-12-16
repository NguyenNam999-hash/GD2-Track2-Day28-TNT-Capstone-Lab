# Bằng chứng kiểm chứng bonus ngày 16/12/2026

Các phép kiểm dưới đây chạy trên các môi trường cô lập. `make up-qwen` đã qua kiểm tra cấu hình Compose và chạy thử Makefile. Các phép kiểm này chưa bao gồm một lượt chạy toàn bộ stack và 10 ca chấp nhận với Qwen.

| Mục | Môi trường và kết quả |
|---|---|
| Qwen cục bộ | Dịch vụ `ollama` và `qwen-init` được khởi động từ profile `qwen`. Job tải model thoát mã 0. Ollama báo `qwen2.5:1.5b`, ID `65ec06548149`, 986 MB, chạy trên CPU. LiteLLM v1.111.0 route alias `llm` tới model này. Trả lời thành công trong 0,28 s khi model đã nạp và gọi được công cụ thử `get_number`. |
| Nối trace | Hàm gọi model của Agent gửi `traceparent` qua LiteLLM v1.111.0 thật đến Qwen. Bộ thu HTTP thử nghiệm nhận JSON ingestion của Agent và OTLP protobuf của LiteLLM. Trace ID `ca20c9b79c1242849d5cfb916e7cf07e`, span Agent `e221fd5375dc4375`, span HTTP LiteLLM `385f181af7c5ac08` lấy span Agent làm cha, và span model `972951e283713562` lấy span HTTP làm cha. Chưa đối chiếu giao diện Langfuse cho lần kiểm này. |
| gVisor | Docker Engine 29.1.3 cô lập trong Ubuntu WSL2, kernel `6.18.33.2-microsoft-standard-WSL2`, runtime `runsc release-20261207.4` với Systrap và image `python:3.12-slim`. FastAPI TestClient gọi `/probe` và `/run` của Sandbox Runner thật. Tính toán ra 42 (exit 0, 2,48 s), thử kết nối bị từ chối vì thiếu đường mạng (exit 1, 1,55 s), thử timeout bị dừng (exit 137, 11,35 s gồm cả khởi động và dọn container). |
| Chaos | Prometheus v3.16.0 dùng rule `observability/prometheus/alerts.yaml` của repo, scrape target thử tại job `research-agent`. Bắt đầu lúc `2026-12-16T07:46:45Z`. Alert kích hoạt sau 122,3 s tính từ khi lệnh stop hoàn tất, rồi target về `up=1` và alert hết sau 60,2 s tính từ khi lệnh start hoàn tất. Bằng chứng CP6 trước đó đã kiểm riêng với `research-agent` thật. |

Trên gVisor, cấu hình chạy có tini và giới hạn 32 tiến trình gặp lỗi khi thực thi Python. Phiên xác minh thành công giữ giới hạn RAM 128 MiB và dùng giới hạn 128 tiến trình cho `runsc`. `runc` vẫn dùng 32 tiến trình.
