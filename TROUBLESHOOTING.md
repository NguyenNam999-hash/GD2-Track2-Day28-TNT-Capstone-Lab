# Gỡ rối (các lỗi đã gặp thật khi xây hệ này)

| Triệu chứng | Nguyên nhân thường gặp |
|---|---|
| Prometheus báo LiteLLM 307 | scrape `/metrics/` (có dấu `/` cuối) |
| LiteLLM không có chi phí của model | thiếu `model_info` cost khi model chưa có trong bảng giá nội bộ |
| Spend của virtual key chậm | ghi theo lô ~1 phút; test phải chờ |
| Script init Postgres không chạy lại | chỉ chạy khi volume rỗng; đổi schema = migration hoặc xóa volume |
| `/chat` trả câu rỗng | `max_tokens` thấp, mô hình dùng hết cho suy luận ẩn |
| Qdrant 401 | thiếu header `api-key`; image Qdrant không có curl nên healthcheck phải đặt ngoài |
| `docker compose up --wait` treo | có service chạy một lần thoát mã 0; tự viết script chờ sẵn sàng |
| Debezium không thấy bảng mới | thêm bảng vào publication và `table.include.list`, đăng ký lại connector |
| Airflow task fail liên tục ở contract | đúng thiết kế: 422 không retry; xem báo cáo trong `contracts/` |
| Alert độ tươi báo sai lúc nhàn rỗi | đừng đo "từ lần publish cuối"; dùng nhịp tim của bước bronze |
| Sandbox: `runsc` không có | gVisor chỉ chạy được trên Linux; macOS/Windows dùng runc + `network none`, `read_only`, `cap_drop ALL`, `no-new-privileges`, user 65534, giới hạn pids/RAM, tmpfs noexec; ghi rõ trong báo cáo (mất phần cộng gVisor, không mất điểm cơ bản) |
| sandbox-runner mount `docker.sock` | rủi ro đã biết (ai chiếm runner là điều khiển được Docker host): chỉ cho lab đơn người dùng, runner không cho người gọi chọn image/mount/mạng, ghi vào mục rủi ro của báo cáo |
| OOM khi chạy đủ 22 container | tăng RAM Docker Desktop, hạ giới hạn ClickHouse (vLLM embedding chiếm ~3,5 GiB trên CPU), chia profile |
| Image không có arm64 | `platform: linux/amd64` và ghi vào báo cáo |
| `postgres` init script `bad interpreter: Permission denied` | script trong `infra/postgres/init/` phải có quyền thực thi (`chmod +x`) |
| `deltalake 1.7` `TableNotFoundError: No table version found` | bổ sung chuỗi vào `_is_missing` của `services/pipeline/app/lake.py` (bảng Delta chưa tồn tại) |
| `mcp` 1.30 `streamable_http_client() got an unexpected keyword argument 'headers'` | tạo `httpx.AsyncClient(headers=...)` rồi truyền `http_client=...` |
| MCP `get_document`/tài liệu thiếu `id` | payload Qdrant lưu `doc_id`; `mcp-knowledge` lọc `doc_id` (hoặc `id`) và trả thêm alias `id` |
| Prometheus báo LiteLLM 401 / pipeline 401 / Qdrant 401 | cấu hình `authorization` (LiteLLM, pipeline) và `http_headers.api-key.files` (Qdrant); file token sinh bởi `init-env.sh` trong `.work/` |
| ClickHouse unhealthy do healthcheck `localhost` | trong container `localhost` phân giải IPv6 `::1`; đổi healthcheck sang `127.0.0.1` |
| Langfuse worker unhealthy | worker bind theo hostname container; healthcheck dùng `require('os').hostname()` thay `127.0.0.1` |
| Langfuse web bị OOM (exit 137) | Node heap vượt `mem_limit: 2g` khi chạy lâu; tăng lên `3g` + `restart: unless-stopped`, hoặc giảm tải; VM Docker cần >= 12 GiB |
| MinIO tự build từ mã nguồn không ghi được volume cũ | image chạy UID 10001; volume tạo bởi image cũ/root phải `chown -R 10001:10001 /data` (volume mới trên máy sạch đã đúng) |
| vLLM embedding OOM/cấu hình `max_model_len` 512 > `sentence_bert_config` 128 | cần `VLLM_ALLOW_LONG_MAX_MODEL_LEN=1` và >= 12 GiB RAM; máy 8 GiB dùng máy chủ ONNX nhẹ `services/embedding-server` cùng alias `embed`, 384 chiều (ghi rõ trong báo cáo) |
| Gemini free tier 429/503 | `agent-api` và `research-agent` retry có backoff; thêm hạn mức mô hình hoặc key trả phí nếu chạy nhiều lần liên tiếp |
