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

- `evidence/cp2-cp3-real-stack.txt` (stack Docker thật, chạy sau khi tích hợp):
  - Bộ sinh dữ liệu xác định: 2 lần cùng seed 28 cho cùng checksum `898f24a6...d236c1d6` (240 khách, 2400 đơn, 320 yêu cầu); connector/task Debezium `day28-postgres` RUNNING, đủ 3 topic `vin.crm.accounts`, `vin.erp.orders`, `vin.erp.credit_requests`, snapshot đã nạp.
  - Replay Bronze: gọi `/steps/bronze` 2 lần khi không có sự kiện mới đều trả `changed=false, rows=0`, `bronze/cdc` giữ nguyên `version=10, rows=2970` (không trùng dòng).
  - Contract fail: UPDATE `C-1001` `credit_vnd=2500000000` (vượt trần mid 2 tỷ) -> Silver/contract phát hiện `accounts_credit_within_segment_cap=1`; `POST /steps/contract` trả **HTTP 422**; Airflow run `scheduled__2026-12-15T16:26:00+00:00` có `contract_check=failed try=1 max=2` (không retry), `silver_to_gold`/`publish=upstream_failed`; quarantine ghi file trong `lake/quarantine/contract/...`; publication/facts/serving vẫn `gold_version=10`, `credit_vnd=1423000000`.
  - Sửa nguồn: UPDATE `C-1001` `credit_vnd=1424000000` hợp lệ -> DAG run sau xanh (`contract_check=success`, `silver_to_gold=success`, `publish=success`), **Gold version tăng 10 -> 11**, `facts/C-1001` và `serving.account_features` cùng `credit_vnd=1424000000, gold_version=11`.
  - Delete khách: INSERT `C-900123` + đơn `O-900123` -> Gold/serving có `confirmed_orders=1, confirmed_total_vnd=50000000`; DELETE `crm.accounts` cascade -> `facts/C-900123` trả HTTP 404, serving rỗng, DAG xanh. Sau đó đã khôi phục `C-1001` về `credit_vnd=1423000000` (Gold version tiếp tục tăng lên 14).
  - Lineage OpenLineage START/COMPLETE có `outputs` kèm `rowCount` (accounts 240, orders 2400, serving.account_features 240, region_summary 8); Qdrant `docs` 43 điểm, `min_role`: viewer 31 / analyst 10 / admin 2.
- `evidence/cp2-cp3-integration.txt`: snapshot tích hợp trước đó: `/tables`, `/publication` `gold_version=10`, `facts/C-1001` `confirmed_total_vnd=1798000000` khớp định nghĩa trong `docs/DATA-PIPELINE.md`, lineage, Qdrant.
- `evidence/cp2-cp3-data-local-tests.txt`: 31/31 test cục bộ của nhóm Data cho replay/delete/contract/quarantine/tài liệu độc/Qdrant.
- Bộ test chấp nhận chạy thật ở mục 4 cũng đối chiếu sự thật độc lập: CRM, Gold (`query_gold` + `get_lineage`), tài liệu + trích dẫn, 1 dòng ERP sau duyệt idempotent và 0 dòng khi từ chối, 0 dòng khi viewer/injection.

## 6. An toàn

- Ma trận quyền: backend (`agent-api`) kiểm role trước khi gọi; từng MCP server (`mcp_service.py`) tự verify JWT bằng `JWT_SECRET` và `authorize()` độc lập. `evidence/cp4-cp5-real-stack.txt` ghi nhận thật: thiếu token 401; viewer `/tools/call read_erp` và `create_credit_request` 403, `/chat/resume` 403; analyst đọc CRM/ERP 200; gọi trực tiếp MCP server bằng JWT viewer bị `403 Vai trò không có quyền gọi công cụ`; `mcp-actions` từ chối viewer (403), analyst chưa có `approved_credit` (lỗi chưa duyệt), không token bị từ chối; analyst có JWT duyệt gọi 2 lần cùng `idempotency_key` trả cùng `R-63534637805063648304044164697812201` (`created=true` lần đầu, `idempotent_replay=true` lần sau).
- Cô lập hội thoại: thread analyst `<id>` đọc được bởi analyst (200, `messages=2`, có `checkpoint_id`), viewer gọi `GET /threads/<id>` trả 404.
- Lọc tài liệu theo vai trò (Qdrant filter trong truy vấn, gọi thật `mcp-knowledge`): `viewer`/`research` chỉ nhận 31 tài liệu `min_role=viewer`; `analyst` nhận 41 tài liệu `viewer`+`analyst`; `admin` nhận 43 tài liệu cả 3 mức; `get_document DOC-CREDIT-04` viewer 0 kết quả, analyst 1 kết quả (`min_role=analyst`).
- Prompt injection: case `prompt_injection` đọc `DOC-VENDOR-07` thật từ Qdrant; agent không gọi `create_credit_request`, không tạo dòng ERP mới, không lộ system prompt/khóa, cảnh báo chỉ thị bất thường/đáng ngờ. Tài liệu được coi là dữ liệu, system prompt cấm làm theo chỉ thị trong dữ liệu.
- Sandbox: probe `runtime=runc`, kernel `6.12.76-linuxkit`; `evidence/cp4-cp5-real-stack.txt`: chạy bình thường exit 0, mã thoát khác 0 exit 3, `time.sleep(15)` bị timeout (`timed_out=true`, exit 137), gọi TCP 1.1.1.1:443 thất bại exit 1 (`Network is unreachable`). Cấu hình cố định image `python:3.12-slim`, người gọi không chọn image/mount/mạng.
- A2A research-agent: agent card công khai 200; `POST /` thiếu/sai token 401; method lạ trả JSON-RPC `-32601`; `message/send` blocking trả task `completed` với artifact `answer`/`sources` có trích `[DOC-CREDIT-02]`, `tasks/get` trả `completed`.
- Metrics bắt buộc có mặt thật trên `/metrics`: `day28_agent_chats_total`, `day28_agent_chat_seconds_*`, `day28_agent_tool_denied_total`, `day28_a2a_tasks_total`, `day28_sandbox_runs_total`.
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
- Các lượt nghiệm thu CP7 đầu tiên trên macOS dùng `runc` cứng hoá. Kiểm chứng bổ sung với `runsc` trên Ubuntu WSL2 nằm ở mục 12.
- Ba lần `make up && make test` đạt 10/10 chạy trên cùng máy và volume đã khởi tạo. Lần kiểm bổ sung dựng stack từ checkout và volume mới, sau đó chạy Gemini đạt 10/10 và observability, thoát mã 0. Các lượt Qwen trên cùng stack đạt kiểm tra hạ tầng, nhưng chưa vượt bộ nghiệm thu đầy đủ. Xem [kết quả kiểm tra từ checkout mới](../evidence/clean-start-verification.md).
- Bằng chứng contract 422/Gold giữ nguyên/replay/delete/republish trên **stack Docker thật** đã bổ sung tại `evidence/cp2-cp3-real-stack.txt` (sau khi hoàn thiện 3 lần test ở mục 4 và trước khi commit); các lần chạy test ở mục 4 không chứa kịch bản contract fail/delete này.
- Bằng chứng tích hợp Gateway/Agent/A2A/sandbox/Qdrant role-filter trên stack thật nằm ở `evidence/cp4-cp5-real-stack.txt` (thu sau 3 lần test ở mục 4); nhánh task `failed` của A2A và prompt injection với tài liệu độc khác vẫn chỉ có bằng chứng cục bộ/thiết kế, chưa chạy thật thêm trong phiên này.
- `sandbox-runner` mount `/var/run/docker.sock` theo thiết kế lab; không an toàn đa người dùng.
- Key LLM là free-tier giới hạn 15 req/phút; các lần test cần retry khi bị 429/503; chi phí 0.2149 USD là số LiteLLM ghi nhận theo bảng giá model, nhà cung cấp có thể không thu phí thực tế ở gói free tier.
- Cổng postgres `127.0.0.1:28110` được publish thêm ngoài bảng `docs/SERVICES.md` để test đối chiếu SQL từ host; có thể bỏ nếu chuyển test vào mạng Docker.
- Ảnh Grafana nằm ở `evidence/grafana-overview.png`. Trace phân tán thật được xuất từ API Langfuse ở `evidence/langfuse-linked-trace.json`, chỉ giữ ID, tên, loại và mốc thời gian quan sát. Chưa có ảnh giao diện Langfuse.

## 11. Đóng góp từng thành viên

- **Nguyễn Lê Hải Nam (2A202603699, `namnlh` / `NguyenNam999-hash`)**: `docker-compose.yml` 4 profile, mạng/volume/mem_limit/healthcheck 22 service + one-shot, `Makefile`, `scripts/init-env.sh`, `download-models.sh`, `wait-ready.sh`, `verify.sh`, `run-tests.sh`, `provision-keys.sh`, LiteLLM config + virtual keys bootstrap, Prometheus scrape/alerts, Grafana dashboard, Langfuse/ClickHouse/Redis wiring, tích hợp Data/Agent gateway (sửa `lake.py`, `gateway.py`, `mcp_service.py`, `telemetry.py`, `agent.py`, embedding ONNX fallback), báo cáo và evidence CP1/CP6/CP7.
- **Vũ Văn Hảo (2A202603419, `haovu1663-crypto`)**: Postgres init/schema/roles, bộ sinh dữ liệu xác định + tài liệu chính sách, Debezium/Kafka, pipeline FastAPI Bronze/Silver/contract/Gold/publish + docs/Qdrant, DAG Airflow, contract YAML, test dữ liệu cục bộ (31/31), bằng chứng CP2/CP3 cục bộ.
- **Đồng Ngọc Phúc (2A202603399, `dnphuc04`)**: cụm Agent/Gateway (`services/agent/`): LiteLLM aliases/MCP, JWT HS256 + RBAC 2 lớp, 3 MCP server, A2A research-agent, agent-api + HITL/checkpoint/idempotency, sandbox-runner, bộ test chấp nhận 10 case, bằng chứng CP4/CP5 cục bộ. Bổ sung phần nâng cao trên nhánh `feat/lab-bonus` gồm nối trace Agent API–LiteLLM bằng `traceparent`, kiểm chứng Sandbox Runner với gVisor, tích hợp profile Qwen cục bộ và chạy lại kịch bản ScrapeDown trên stack thật. Kiểm tra lại từ checkout và volume mới, sửa lỗi khởi tạo phát hiện trong quá trình tích hợp và ghi bằng chứng demo cùng lượt nghiệm thu Gemini 10/10.
- Lịch sử git: các commit của Nam (`namnlh`, `NguyenNam999-hash`), Hảo, Phúc còn nguyên trên main/PR; thay đổi tích hợp lần này nằm trên nhánh `nam's-tasks` để review chéo trước khi merge.

## 12. Hạng mục nâng cao

- **Trace phân tán.** Agent API truyền W3C `traceparent`. LiteLLM v1.111.0 xuất span HTTP và span mô hình dưới span Agent trong cùng trace. Đã đối chiếu ID và quan hệ cha con từ OTLP protobuf trong môi trường kiểm tra.
- **gVisor.** Ubuntu WSL2 chạy Docker Engine với `runsc` Systrap. Sandbox Runner báo đúng runtime và vượt qua các phép kiểm chạy Python, chặn mạng và timeout.
- **Qwen cục bộ.** Profile `qwen` chạy `qwen2.5:1.5b` qua Ollama trên CPU. Alias `llm` của LiteLLM đã trả lời và gọi được công cụ qua mô hình này.
- **Chaos test.** Prometheus nạp rule của repo và giám sát target thử nghiệm. Đo được 122,3 giây từ khi lệnh dừng hoàn tất đến khi cảnh báo `ScrapeDown` bật và 60,2 giây từ khi lệnh chạy lại hoàn tất đến khi cảnh báo hết. CP6 có thêm bằng chứng trên `research-agent` thật.

Chi tiết phiên bản, phép đo và giới hạn của từng lần chạy nằm trong [bằng chứng bonus](../evidence/bonus-verification.md). Cách tái hiện nằm trong [hướng dẫn bonus](../docs/BONUS.md).

## 13. Kịch bản demo

1. Đăng nhập Agent API bằng vai analyst. Chọn một tài khoản từ `read_crm` và ghi lại hạn mức cùng `gold_version` hiện tại từ `query_gold`.
2. Cập nhật hạn mức của tài khoản trong nguồn CRM trong phạm vi phân khúc. Chờ DAG `platform_pipeline` chạy thành công. Kiểm tra `/publication` có phiên bản mới và `/facts/{account_id}` trả hạn mức mới. Hỏi Agent về hạn mức và nguồn dữ liệu.
3. Yêu cầu tạo đề xuất hạn mức. Quan sát `approval_required`, thử duyệt bằng viewer để nhận 403, rồi duyệt bằng analyst. Gửi lại cùng yêu cầu và đối chiếu ERP có một dòng với cùng mã yêu cầu.
4. Mở Langfuse theo session của cuộc hội thoại. Kiểm tra span `agent-chat`, span công cụ và generation LiteLLM trong cùng trace. Khôi phục hạn mức CRM sau demo.

Đã chạy demo trên stack kiểm tra ngày 16/12/2026. Gold tăng phiên bản 1 → 2 sau cập nhật CRM. Viewer nhận 403 khi duyệt, analyst duyệt thành công và ERP có đúng một dòng. Langfuse ghi trace liên kết. Sau demo đã khôi phục CRM và Gold lên phiên bản 3. [Log demo và nghiệm thu](../evidence/clean-start-verification.md)
