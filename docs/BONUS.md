# Kiểm chứng các mục nâng cao

## Qwen cục bộ và trace phân tán

Chạy `make up-qwen` để bật profile `qwen`. Ollama tải `qwen2.5:1.5b` một lần vào volume, rồi LiteLLM dùng mô hình này qua alias `llm`. Lần đầu cần mạng để tải image, trọng số Qwen và các thành phần của lab. Chạy lại `make up` để dùng nhà cung cấp từ `.llm.env`. Có thể chọn biến thể Qwen khác qua `QWEN_MODEL` và đặt `QWEN_MEMORY` phù hợp với RAM của máy. Truyền cùng giá trị `QWEN_MODEL` khi chạy phép kiểm bên dưới.

Sau khi stack sẵn sàng, nạp biến môi trường của lab rồi chạy các lệnh dưới đây với Python có `httpx`:

```bash
set -a
. ./.env
set +a

python3 scripts/verify-bonus.py qwen
python3 scripts/verify-bonus.py trace
```

Phép kiểm Qwen đối chiếu cấu hình alias và yêu cầu mô hình trả lời, sau đó gọi một công cụ thử. Phép kiểm trace gửi yêu cầu qua Agent API rồi tìm generation của LiteLLM nằm dưới span `agent-chat` trong cùng trace Langfuse.

## gVisor trên Linux

Cài `runsc` cho Docker Engine Linux và xác minh runtime xuất hiện trong `docker info`. Khởi động stack với `SANDBOX_RUNTIME=runsc make up` hoặc `SANDBOX_RUNTIME=runsc make up-qwen`. Chế độ này yêu cầu đúng gVisor. Chạy `python3 scripts/verify-bonus.py gvisor` để đối chiếu runtime ở probe và kết quả chạy Python. [Hướng dẫn Docker của gVisor](https://gvisor.dev/docs/user_guide/quick_start/docker/)

## Chaos test

Khi `research-agent` đang được scrape thành công, chạy `python3 scripts/verify-bonus.py chaos`. Với profile Qwen, thêm `-f docker-compose.yml -f compose.qwen.yml` và đặt `COMPOSE_PROFILES=core,data,agents,observability,qwen`. Phép kiểm dừng riêng `research-agent`, đo thời gian tới lúc `ScrapeDown` báo lỗi, khởi động lại service và đo thời gian phục hồi. Script luôn thử khởi động lại service khi thoát khỏi bước gây lỗi.

Kết quả đã đo trong các môi trường kiểm tra nằm ở [bằng chứng bonus](../evidence/bonus-verification.md).
