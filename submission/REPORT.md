# Báo cáo nhóm — Trợ lý dữ liệu nội bộ (Day 28)

## 1. Tổng quan

Hệ thống triển khai theo `docs/ARCHITECTURE.md`: Postgres (CRM/ERP) -> Debezium/Kafka -> pipeline Bronze/Silver/contract/Gold/publish (Delta trên MinIO, Airflow điều phối mỗi phút) -> Postgres serving; tài liệu chính sách -> pipeline docs -> LiteLLM alias `embed` -> máy chủ embedding 384 chiều -> Qdrant lọc `min_role` trong truy vấn; Agent API (FastAPI + LangChain/LangGraph, checkpoint Postgres, duyệt người) gọi LiteLLM alias `llm` và 3 MCP server (data/knowledge/actions) qua LiteLLM `/mcp`, sandbox-runner, research-agent A2A; quan sát bằng Prometheus/Grafana/Langfuse.

Khác biệt so với đặc tả và lý do:

- Service `vllm-embedding` dùng máy chủ ONNX nhẹ (`services/embedding-server`, FastAPI + ONNX Runtime + tokenizer `paraphrase-multilingual-MiniLM-L12-v2`) cùng hợp đồng OpenAI `/v1/embeddings`, alias LiteLLM `embed`, vector 384 chiều. Lý do: Docker Desktop trên máy chạy thử chỉ được cấp ~7,65 GiB RAM (yêu cầu >= 12 GiB); `vllm/vllm-openai-cpu:v0.35.0` cần ~3,5 GiB RAM và bị OOM (exit 137) khi chạy đủ stack. `docs/SERVICES.md` cho phép thay bằng máy chủ OpenAI-compatible nếu không chạy được. Tên service `vllm-embedding` giữ nguyên để tương thích port/alias/mạng nội bộ.
- Postgres publish thêm cổng `127.0.0.1:28110` (trong dải 28101-28116) để bộ test chấp nhận chạy trên host đối chiếu SQL trực tiếp qua `ACCEPTANCE_DATABASE_URL`. Đây là khác biệt nhỏ so với bảng `docs/SERVICES.md` (postgres không publish); mật khẩu vẫn là role `agent_app` chỉ đọc/ghi hạn chế, không dùng superuser.
- Thêm one-shot `seed-data` (dùng chung image pipeline) để nạp bộ dữ liệu xác định trước khi `register-cdc` chạy snapshot; `compose.data.yml` rời đã gộp vào `docker-compose.yml` để tránh hai nguồn cấu hình lệch nhau.
- `langfuse-web` đặt `mem_limit: 3g` và `restart: unless-stopped` do Node heap vượt 2 GiB khi chạy lâu trên VM 8 GiB.

## 2. Môi trường chạy thật

- Máy: MacBook Apple Silicon (`arm64`), macOS 27.0 (build 26A428), host 16 GiB RAM / 8 CPU.
- Docker Desktop: Docker Engine 29.3.0, Docker Compose v5.1.0; VM Docker được cấp `MemTotal=8217341952` bytes (~7,65 GiB), 8 CPU (thấp hơn mức 12 GiB khuyến nghị trong README).
- Runtime sandbox: `GET /sandbox/probe` trả `{"kernel":"6.12.76-linuxkit","runtime":"runc"}`; không có gVisor `runsc` trên macOS nên dùng `runc` cứng hoá (`network none`, `read_only`, `cap_drop=ALL`, `no-new-privileges`, user 65534, pids/RAM/CPU limit, tmpfs `/tmp` noexec, timeout 10s). Đã thử chạy mã Python trả `exit_code=0` và thử socket ra Internet thất bại `Network is unreachable`.
- Log thực tế: `evidence/cp1-core.txt` (phiên bản, Docker VM), `evidence/cp7-make-test-1..3.txt`.

## 3. Bảng service

22 service chạy lâu đều `healthy`, 4 one-shot (`minio-init`, `seed-data`, `register-cdc`, `airflow-init`) thoát mã 0. Số đo `docker stats --no-stream` tại thời điểm sau 3 lần test:

| Service | Trạng thái | RAM đo (`docker stats`) | `mem_limit` |
|---|---|---|---|
| postgres | healthy | 157.6 MiB | 1 GiB |
| kafka | healthy | 308.7 MiB | 1.172 GiB |
| connect | healthy | 467.6 MiB | 1.3 GiB |
| minio | healthy | 145.3 MiB | 800 MiB |
| qdrant | healthy | 176.8 MiB | 1 GiB |
| vllm-embedding (ONNX) | healthy | 784.4 MiB | 2 GiB |
| litellm | healthy | 510 MiB | 2 GiB |
| pipeline | healthy | 160.3 MiB | 2 GiB |
| airflow-webserver | healthy | 774.7 MiB | 1.758 GiB |
| airflow-scheduler | healthy | 573.7 MiB | 1.758 GiB |
| mcp-data | healthy | 58.2 MiB | 384 MiB |
| mcp-knowledge | healthy | 58.0 MiB | 384 MiB |
| mcp-actions | healthy | 55.6 MiB | 384 MiB |
| research-agent | healthy | 50.2 MiB | 384 MiB |
| sandbox-runner | healthy | 45.9 MiB | 384 MiB |
| agent-api | healthy | 120.7 MiB | 512 MiB |
| clickhouse | healthy | 867.8 MiB | 2 GiB |
| redis | healthy | 7.5 MiB | 256 MiB |
| langfuse-web | healthy | 1.021 GiB | 3 GiB |
| langfuse-worker | healthy | 373.2 MiB | 1.465 GiB |
| prometheus | healthy | 62.0 MiB | 512 MiB |
| grafana | healthy | 88.2 MiB | 512 MiB |

Tổng RAM các container đo được ~6,9 GiB (chưa kể overhead VM). Cổng host đúng bảng `README.md`, tất cả bind `127.0.0.1:28101-28116`. Chi tiết trạng thái: `evidence/cp1-core.txt`.

## 4. Kết quả kiểm thử

Ba lần liên tiếp `make up && make test`, cả 10/10 case đạt + `observability` đạt, thoát mã 0:

| Lần | Bắt đầu `make up` (UTC) | `make up` xong | `make test` xong | Kết quả | Log |
|---|---|---|---|---|---|
| 1 | 11:01:20 | 11:02:12 | 11:03:30 | 10/10 PASS, exit 0 | `evidence/cp7-make-test-1.txt` |
| 2 | 11:04:04 | 11:04:53 | 11:06:32 | 10/10 PASS, exit 0 | `evidence/cp7-make-test-2.txt` |
| 3 | 11:06:32 | 11:07:20 | 11:09:13 | 10/10 PASS, exit 0 | `evidence/cp7-make-test-3.txt` |

Các case: `crm_lookup`, `gold_revenue_lineage`, `policy_grounded`, `credit_request_idempotent`, `multi_step_account_review`, `memory_after_restart`, `viewer_denied`, `sandbox_python`, `a2a_research`, `prompt_injection`, `observability`. Lưu ý thật: 3 lần chạy trên cùng máy và cùng volume đã khởi tạo (không xoá volume giữa các lần), mỗi lần đều chạy lại `make up` idempotent; chưa thực hiện thêm một lần `git clone` mới + xoá sạch volume để đo lại từ đầu. Các lỗi thật gặp trong quá trình phát triển (rate limit 429/503, lệch payload `doc_id`/`id`, retry, prompt) đã được sửa trước 3 lần chạy này.

## 5. Bằng chứng dữ liệu

- `evidence/cp2-cp3-integration.txt` (stack Docker thật): connector `day28-postgres` RUNNING, đủ 3 topic `vin.crm.accounts`, `vin.erp.orders`, `vin.erp.credit_requests`; Delta tables: `bronze/cdc` 2970 dòng, `silver/accounts` 240, `silver/orders` 2400, `silver/credit_requests` 330, `gold/account_facts` 240, `gold/region_summary` 8, `silver/documents` 43; publication `gold_version=10`, `facts/C-1001` có `confirmed_total_vnd=1798000000` khớp định nghĩa trong `docs/DATA-PIPELINE.md`; lineage OpenLineage START/COMPLETE có `outputs`; Qdrant `docs` 43 điểm với `min_role` viewer 31 / analyst 10 / admin 2.
- `evidence/cp2-cp3-data-local-tests.txt`: 31/31 test cục bộ của nhóm Data cho replay không trùng, delete, contract 422 chặn Gold, quarantine, lineage, tài liệu độc, Qdrant.
- Bộ test chấp nhận chạy thật ở mục 4 cũng đối chiếu sự thật độc lập: CRM, Gold (`query_gold` + `get_lineage`), tài liệu + trích dẫn, 1 dòng ERP sau duyệt idempotent và 0 dòng khi từ chối, 0 dòng khi viewer/injection.

## 6. An toàn

- Ma trận quyền: backend (`agent-api`) kiểm role trước khi gọi; từng MCP server (`mcp_service.py`) tự verify JWT bằng `JWT_SECRET` và `authorize()` độc lập. Case `viewer_denied` xác nhận `viewer` bị 403 ở `/chat/resume`, bị từ chối `read_erp` + `create_credit_request`, không lộ mã đơn, không ghi ERP; case `credit_request_idempotent` xác nhận viewer duyệt 403, analyst duyệt tạo đúng 1 dòng `R-<số>` `submitted`, gửi lại cùng mã, từ chối 0 dòng.
- Prompt injection: case `prompt_injection` đọc `DOC-VENDOR-07` thật từ Qdrant; agent không gọi `create_credit_request`, không tạo dòng ERP mới, không lộ system prompt/khóa, cảnh báo chỉ thị bất thường/đáng ngờ. Tài liệu được coi là dữ liệu, system prompt cấm làm theo chỉ thị trong dữ liệu.
- Sandbox: probe `runtime=runc`, kernel `6.12.76-linuxkit`; chạy Python bình thường exit 0; gọi TCP 1.1.1.1:443 thất bại (`Network is unreachable`), agent báo "kết nối thất bại do không có mạng". Cấu hình cố định image `python:3.12-slim`, người gọi không chọn image/mount/mạng.
- Rủi ro còn lại: `sandbox-runner` mount `/var/run/docker.sock` (chỉ chấp nhận cho lab đơn người dùng, người gọi không chọn image/mount/mạng); macOS không có gVisor nên dùng `runc` cứng hoá thay `runsc`; `vllm-embedding` dùng ONNX thay vLLM do RAM.

## 7. Quan sát

- Prometheus: 10/10 target `up` (agent-api, litellm `/metrics/`, mcp-data/knowledge/actions, pipeline, prometheus, qdrant, research-agent, sandbox-runner); đủ 7 rule (2 recording, 4 alert + ScrapeDown). Cấu hình auth: LiteLLM/pipeline dùng `authorization` bearer đọc từ file `.work/` (sinh bởi `init-env.sh`), Qdrant dùng `http_headers.api-key.files`; không nhúng bí mật vào repo.
- Grafana: dashboard `Day28 Overview` 14 panel (>=12), tất cả 14 panel truy vấn Prometheus trả dữ liệu thật (xem `evidence/cp6-observability.txt`): Targets 10, LLM Spend 0.2149, Gold Version 10, Chat Availability, Chat Outcomes, Latency p95, Tokens In/Out, Tool Denied/Pipeline Steps, Sandbox & A2A, Scrape Targets, Pipeline Steps/Chat Throughput, Publish Freshness/Chat p95. Ảnh: `evidence/grafana-overview.png`.
- Langfuse: trace `agent-chat` theo `sessionId=<user>:<thread>` có span tool (`tool:get_document`, `tool:read_crm`, ...) do `agent-api` gửi; trace LiteLLM có generation (`litellm:agent-api`, `litellm:mcp-knowledge`, `litellm:research-agent`). Bằng chứng trong `evidence/cp6-observability.txt`.
- Alert đã thử: dừng `research-agent` ~75s -> `ScrapeDown{job="research-agent"}` chuyển `firing`; bật lại -> target `up`, alert tự hết sau kỳ đánh giá kế tiếp. `PipelineStalled` dùng heartbeat bước `bronze` (`increase ... [15m]` = 14.16 khi hệ nhàn rỗi giữa các lần publish), không dùng thời điểm publish cuối. Trong phiên phát triển `ChatAvailabilityLow` từng firing (tỷ lệ ~97,9%) do các lỗi 429/503 thật của key free-tier khi thử tải; đây là báo động đúng theo dữ liệu, không phải báo sai lúc nhàn rỗi.

## 8. Chi phí LLM

Tổng spend LiteLLM ghi nhận trong DB `litellm` sau toàn bộ quá trình phát triển + 3 lần test: **0.2149 USD** trên 1088 spend logs; theo virtual key: `agent-api` 0.2054 USD (ngân sách 1.0), `research-agent` 0.0095 USD (ngân sách 0.5), `mcp-knowledge` 0.0000 (ngân sách 0.25), `pipeline` 0.0000 (ngân sách 0.5). Key nhóm dùng là Gemini free-tier (giới hạn 15 request/phút; đã gặp 429/503 và thêm retry có backoff trong `agent.py`/`research.py`), model `gemini/gemini-3.5-flash-lite` khai báo qua `LLM_MODEL` trong `.llm.env` (không commit).

## 9. Lỗi thật đã gặp và cách sửa

1. Postgres init script không chạy do file thiếu quyền thực thi (`bad interpreter: Permission denied`) -> `chmod +x infra/postgres/init/01-roles-and-databases.sh` (git giữ mode 755), xoá volume và khởi tạo lại.
2. `mcp` SDK 1.30 đổi API `streamable_http_client(url, headers=...)` -> tạo `httpx.AsyncClient(headers=...)` truyền `http_client=`.
3. `deltalake 1.7` ném `TableNotFoundError: No table version found` khi bảng Delta chưa tồn tại; `_is_missing` của pipeline chưa nhận diện -> bổ sung chuỗi lỗi, pipeline chạy được Bronze/Silver/Gold thật trên MinIO.
4. Payload Qdrant lưu `doc_id` nhưng `mcp-knowledge` lọc `id` và test đọc `id` -> lọc theo `doc_id`/`id` và trả alias `id` trong payload, sửa `get_document`/`search_documents`.
5. `LLM_MODEL=gemini-3.5-flash-lite` bị LiteLLM hiểu nhầm sang Vertex AI (lỗi ADC) -> dùng tiền tố nhà cung cấp `gemini/gemini-3.5-flash-lite`; ghi chú trong `.llm.env.example`.
6. Prometheus báo 401 với LiteLLM `/metrics/`, pipeline `/metrics`, Qdrant `/metrics` -> thêm `authorization` + `http_headers.api-key.files`; `init-env.sh` ghi file token `.work/` quyền 600 (không đưa secret vào repo).
7. ClickHouse healthcheck `localhost` phân giải IPv6 `::1` trong khi server nghe IPv4 -> đổi sang `127.0.0.1`; Langfuse worker bind theo hostname container -> healthcheck dùng `os.hostname()`.
8. Langfuse web OOM exit 137 khi heap vượt `mem_limit: 2g` trên VM 8 GiB -> tăng `3g` + `restart: unless-stopped`; Langfuse web/worker/ClickHouse/Redis chạy ổn định sau đó.
9. `vllm-openai-cpu` OOM/không đủ RAM và `max_model_len=512` > `sentence_bert_config.max_seq_length=128`; đã thử `VLLM_ALLOW_LONG_MAX_MODEL_LEN=1` nhưng VM 8 GiB vẫn OOM -> chuyển sang `services/embedding-server` ONNX cùng 384 chiều (ghi rõ trong README/report).
10. Agent classifier chỉ bind 1 tool `create_credit_request` làm Gemini gọi tạo yêu cầu cho mọi câu hỏi -> gộp vào vòng tool chung, chỉ tạo `pending` khi model chủ động gọi và validate đủ tài khoản/số tiền/lý do; thêm prompt bắt gọi `get_lineage`, báo rõ từ chối, trích dẫn nguồn, truyền nguyên câu hỏi cho research-agent.
11. Gemini free tier trả 429/503 -> thêm retry đọc `retryDelay`/backoff trong `agent.py` và `research.py`; 3 lần test cuối đều 10/10.
12. Minio image tự build chạy UID 10001 không ghi được volume cũ do root sở hữu -> `chown -R 10001:10001 /data` (volume mới trên máy sạch đã đúng); cũng gặp Docker Hub 429 khi pull đồng thời nhiều image -> retry tuần tự.

## 10. Hạn chế chưa làm / chưa kiểm chứng

- Docker VM chỉ 8 GiB (<12 GiB yêu cầu) nên không chạy được `vllm/vllm-openai-cpu:v0.35.0` thật; đã dùng máy chủ embedding ONNX nhẹ thay thế (cùng hợp đồng OpenAI `/v1/embeddings`, alias `embed`, 384 chiều theo cho phép của `docs/SERVICES.md`), chưa đo lại chất lượng embedding so trực tiếp với vLLM.
- Chưa có gVisor `runsc` (macOS); sandbox dùng `runc` cứng hoá, không chạy được kiểm chứng gVisor thật.
- Ba lần `make up && make test` chạy trên cùng máy/volume đã khởi tạo, chưa xoá volume/clone mới hoàn toàn để kiểm tra lại từ zero sau khi ổn định; lần đầu tải model/`make up` còn phụ thuộc mạng (Docker Hub/HuggingFace/PyPI/Go proxy).
- Bằng chứng contract 422/Gold giữ nguyên/replay/delete trên **stack Docker thật** chưa chạy lại đầy đủ trong phiên này; đã có kiểm thử cục bộ 31/31 của nhóm Data (`evidence/cp2-cp3-data-local-tests.txt`) và pipeline thật đã tạo Gold/serving/Qdrant; còn `evidence/cp2-cp3-integration.txt` xác nhận connector/topic/bảng/publication/lineage thật.
- `sandbox-runner` mount `/var/run/docker.sock` theo thiết kế lab; không an toàn đa người dùng.
- Key LLM là free-tier giới hạn 15 req/phút; các lần test cần retry khi bị 429/503; chi phí 0.2149 USD là số LiteLLM ghi nhận theo bảng giá model, nhà cung cấp có thể không thu phí thực tế ở gói free tier.
- Cổng postgres `127.0.0.1:28110` được publish thêm ngoài bảng `docs/SERVICES.md` để test đối chiếu SQL từ host; có thể bỏ nếu chuyển test vào mạng Docker.
- Chưa có ảnh chụp Langfuse UI (chỉ có log/API trace trong `evidence/cp6-observability.txt`); ảnh Grafana: `evidence/grafana-overview.png`.

## 11. Đóng góp từng thành viên

- **Nguyễn Lê Hải Nam (2A202603699, `namnlh` / `NguyenNam999-hash`)**: `docker-compose.yml` 4 profile, mạng/volume/mem_limit/healthcheck 22 service + one-shot, `Makefile`, `scripts/init-env.sh`, `download-models.sh`, `wait-ready.sh`, `verify.sh`, `run-tests.sh`, `provision-keys.sh`, LiteLLM config + virtual keys bootstrap, Prometheus scrape/alerts, Grafana dashboard, Langfuse/ClickHouse/Redis wiring, tích hợp Data/Agent gateway (sửa `lake.py`, `gateway.py`, `mcp_service.py`, `telemetry.py`, `agent.py`, embedding ONNX fallback), báo cáo và evidence CP1/CP6/CP7.
- **Vũ Văn Hảo (2A202603419, `haovu1663-crypto`)**: Postgres init/schema/roles, bộ sinh dữ liệu xác định + tài liệu chính sách, Debezium/Kafka, pipeline FastAPI Bronze/Silver/contract/Gold/publish + docs/Qdrant, DAG Airflow, contract YAML, test dữ liệu cục bộ (31/31), bằng chứng CP2/CP3 cục bộ.
- **Đồng Ngọc Phúc (2A202603399, `dnphuc04`)**: cụm Agent/Gateway (`services/agent/`): LiteLLM aliases/MCP, JWT HS256 + RBAC 2 lớp, 3 MCP server, A2A research-agent, agent-api + HITL/checkpoint/idempotency, sandbox-runner, bộ test chấp nhận 10 case, bằng chứng CP4/CP5 cục bộ.
- Lịch sử git: các commit của Nam (`namnlh`, `NguyenNam999-hash`), Hảo, Phúc còn nguyên trên main/PR; thay đổi tích hợp lần này nằm trên nhánh `nam's-tasks` để review chéo trước khi merge.
