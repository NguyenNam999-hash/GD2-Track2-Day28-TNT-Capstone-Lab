# CP4–CP5 · Kiểm tra cục bộ

Chạy trên Windows với Python 3.13.17 và môi trường ảo riêng.

| Kiểm tra | Kết quả |
|---|---|
| `python -m compileall -q services/agent tests/run_acceptance.py` | Thành công |
| `python -m pip check` trong môi trường kiểm tra | Không có xung đột dependency |
| Import Agent API, Research Agent, sandbox và liệt kê công cụ MCP | Thành công, ba server đăng ký lần lượt 5, 2, 1 công cụ |
| FastAPI TestClient | Đăng nhập analyst thành công. Viewer resume và gọi ghi trực tiếp bằng analyst đều trả 403. Agent card trả 200. Sandbox probe thiếu bearer trả 401 |
| MCP Actions qua HTTP in-process | Từ chối khi thiếu JWT, JWT hết hạn, viewer gọi ghi hoặc analyst dùng JWT chưa có phê duyệt |
| LangGraph qua InMemorySaver, ghi ERP giả lập | Graph tạm dừng trước khi xử lý quyết định. Từ chối không gọi ghi. Duyệt gọi ghi và xóa trạng thái chờ |
| A2A JSON-RPC qua TestClient, giả lập MCP và mô hình | Tác vụ chuyển sang completed/failed, lưu được kết quả và trả lại qua tasks/get |

Chưa chạy qua LiteLLM, Postgres, Qdrant, Langfuse hoặc Docker container thật. `docker compose config --quiet` báo thiếu tệp Compose và `docker info` không kết nối được Docker Engine. Bộ chấp nhận 10 ca và xác minh checkpoint sau restart còn chờ tích hợp.


## Rà soát trước commit

- Docker Engine 29.6.1 chạy được. Sandbox đã chạy thành công ba ca độc lập, gồm chương trình bình thường, mã thoát khác 0 và timeout. Dùng image Python 3.11 đã có sẵn để kiểm runner. Chưa xác minh image Python 3.12 vì lần kéo image lỗi DNS.
- MCP Actions ghi vào Postgres 16 thử nghiệm qua HTTP sau khi nhận JWT duyệt. Gửi lại cùng khóa giữ đúng một dòng ERP. Agent API khởi động và tạo bảng checkpoint trong cùng Postgres thử nghiệm.
- Sau khi cập nhật từ `origin/main` tại `c4d7c48`, Compose của Platform đã có khai báo service nhưng vẫn trỏ các thư mục placeholder. Cấu hình LiteLLM được Compose mount chưa khai báo ba MCP upstream. Chưa chạy `make up && make test`, cấp virtual key qua LiteLLM thật hay kiểm chứng checkpoint sau restart.
