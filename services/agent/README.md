# CP4–CP5 · Gateway, công cụ và Agent

Dùng chung build context `services/agent`. Các process Python nghe cổng nội bộ 8000. Platform gắn cổng host, mạng, healthcheck và giới hạn RAM theo `docs/SERVICES.md`.

| Service | Lệnh chạy trong image | Cấu hình riêng |
|---|---|---|
| agent-api | `uvicorn agent:app --host 0.0.0.0 --port 8000` | `AGENT_DATABASE_URL` (DB agent, role agent_state), `JWT_SECRET`, `ANALYST_PASSWORD`, `VIEWER_PASSWORD`, `SANDBOX_TOKEN`, `A2A_TOKEN`, virtual key |
| mcp-data | `uvicorn mcp_service:app --host 0.0.0.0 --port 8000` | `MCP_SERVICE=data`, `APP_DATABASE_URL` (capstone, agent_app), `JWT_SECRET`, `PIPELINE_TOKEN` |
| mcp-knowledge | cùng lệnh MCP | `MCP_SERVICE=knowledge`, `JWT_SECRET`, `QDRANT_API_KEY`, virtual key |
| mcp-actions | cùng lệnh MCP | `MCP_SERVICE=actions`, `APP_DATABASE_URL`, `JWT_SECRET` |
| research-agent | `uvicorn research:app --host 0.0.0.0 --port 8000` | `A2A_TOKEN`, `JWT_SECRET`, virtual key |
| sandbox-runner | `uvicorn sandbox:app --host 0.0.0.0 --port 8000` | `SANDBOX_TOKEN`, Docker API dành cho runner, nạp trước image `python:3.12-slim` |

LiteLLM đọc `litellm.yaml`, `LITELLM_DATABASE_URL`, `LITELLM_MASTER_KEY` và khóa nhà cung cấp từ `.llm.env`. Sau khi LiteLLM và MCP sẵn sàng, dùng `python gateway_keys.py SERVICE OUTPUT` trong bước bootstrap để ghi virtual key riêng cho từng service. Lưu OUTPUT trong volume/thư mục secrets đã được bỏ qua bởi Git. Tên biến tại consumer là `LITELLM_VIRTUAL_KEY`. URL nội bộ mặc định dùng DNS theo tên service. Xem các biến *_URL trong mã nếu platform chọn cổng nội bộ khác.

MCP Actions kiểm tra claim `approved_credit` trong JWT ngắn hạn do Agent API ký sau khi người dùng duyệt. Luồng ghi cần quyền SELECT/INSERT trên `erp.credit_requests` và ràng buộc UNIQUE trên `idempotency_key`. Agent giữ checkpoint trong DB agent, khóa giao dịch theo thread để xử lý duyệt đồng thời, và tái dùng khóa idempotency khi thử lại.

Trên máy có runtime `runsc`, runner chọn gVisor. Trên Docker Desktop Windows/macOS, runner dùng `runc` cứng hóa như trong đặc tả. Docker API chỉ cấp cho runner. Container con nhận mã qua đối số với image, mạng và giới hạn do runner đặt.

Đặt `LANGFUSE_HOST`, `LANGFUSE_PUBLIC_KEY` và `LANGFUSE_SECRET_KEY` cho trace `agent-chat` của Agent API. Agent ghi tên trace, session và kết quả xử lý, còn LiteLLM gửi trace mô hình qua callback.

Makefile của Platform có thể gọi `python tests/run_acceptance.py` từ thư mục gốc sau khi stack sẵn sàng. Bộ chạy cần `ANALYST_PASSWORD`, `VIEWER_PASSWORD`, `ACCEPTANCE_DATABASE_URL` (DSN có quyền đọc ERP), `LANGFUSE_PUBLIC_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` và quyền restart service `agent-api` qua Docker Compose. Nếu chạy test trong container, cần chọn đường chạy có thể kiểm tra cả restart và log. Đặt `ACCEPTANCE_INJECTION_DOC` nếu Data dùng mã tài liệu khác ví dụ trong đề. Dữ liệu ERP dùng trong bài kiểm thử được giữ lại để đối chiếu.

Tích hợp thực tế (đã kiểm chứng trên stack Docker, xem `evidence/cp4-cp5-real-stack.txt`):

- `make up` gọi `scripts/provision-keys.sh` để chạy `gateway_keys.py` cấp virtual key LiteLLM riêng (`agent-api`, `research-agent`, `mcp-knowledge`, `pipeline`) vào `.work/keys/*.env` (chmod 600, gitignored); các service đọc key lúc khởi động, không nhúng key vào compose.
- Agent gọi MCP qua LiteLLM `/mcp` bằng header `x-litellm-api-key` và `x-mcp-<server>-authorization`; MCP SDK 1.30 dùng `httpx.AsyncClient(headers=...)` truyền `http_client` cho `streamable_http_client`.
- `mcp-knowledge` lọc `min_role` trong truy vấn Qdrant (`viewer`/`research` chỉ thấy 31 tài liệu viewer, `analyst` 41, `admin` 43) và trả payload có cả `doc_id` lẫn alias `id`; `get_document` lọc theo `doc_id`/`id`.
- `agent-api` ghi trace `agent-chat` kèm span `tool:<tên>` lên Langfuse; LiteLLM gửi generation traces; retry 429/503 có backoff cho LLM free-tier.
- Mỗi MCP server có `/metrics` (Prometheus scrape được) ngoài `/health`; sandbox probe trả `{"kernel": "...","runtime":"runc"}` trên macOS (không có `runsc`).
