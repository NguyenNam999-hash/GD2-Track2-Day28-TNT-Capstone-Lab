# Capstone Day 28 · Trợ lý dữ liệu nội bộ

Nền tảng "trợ lý dữ liệu nội bộ" chạy bằng Docker Compose trên laptop: Postgres (CRM/ERP) -> Debezium/Kafka -> Delta lakehouse trên MinIO (Bronze/Silver/Gold) -> publishing; tài liệu chính sách -> Qdrant; Agent API + LiteLLM + 3 MCP server + A2A research-agent + sandbox; Prometheus/Grafana/Langfuse. Người dùng hỏi bằng tiếng Việt qua agent, có phân quyền, duyệt người trước khi ghi ERP, trace và metrics.

Đặc tả chi tiết nằm trong `docs/ARCHITECTURE.md`, `docs/SERVICES.md`, `docs/DATA-SPEC.md`, `docs/API-SPEC.md`, `tests/ACCEPTANCE.md`, `RUBRIC.md` và `SUBMISSION.md`. Phân công nhóm ở `CHIA_VIEC.md`, thành viên ở `TEAM.md`.

## Yêu cầu

- Docker Desktop/Engine có `docker compose` v2; cấp >= 12 GiB RAM và 6 CPU cho Docker (stack ~22 container, ~9–10 GiB RAM thực đo khi chạy đủ).
- `git`, `make`, `python3` (3.11+), `curl`, `jq` (tuỳ chọn cho `make verify`).
- Mạng Internet khi build/pull image và khi agent gọi nhà cung cấp mô hình.
- File `.llm.env` riêng (không commit) chứa `LLM_API_KEY` và `LLM_MODEL` của nhóm; xem `.llm.env.example`.

## Chạy từ máy sạch (<= 10 lệnh)

```bash
cp .llm.env.example .llm.env
chmod 600 .llm.env
# Sửa .llm.env: điền LLM_API_KEY và LLM_MODEL (model hỗ trợ tool calling, tiếng Việt, context >= 32k)
make up
make verify
make test
```

Ghi chú:
- `make up` tự sinh `.env` (secret ngẫu nhiên, quyền 600) từ `.env.example` nếu chưa có, tải mô hình embedding vào `./models` (tương đương `make models`) rồi `docker compose up -d --build`, sau đó chờ các service sẵn sàng bằng `scripts/wait-ready.sh` (không dùng `docker compose up --wait` vì service one-shot thoát mã 0).
- Chạy lại `make up` trên hệ đang chạy không xoá volume/dữ liệu.
- Dùng `make up-qwen` để khởi động bằng Qwen cục bộ. Xem [hướng dẫn và kiểm chứng các mục nâng cao](docs/BONUS.md).
- Dừng stack, giữ volume: `make stop`. Xem trạng thái: `make status`. Xem log: `make logs`.
- Đổi schema Postgres: init script chỉ chạy khi volume rỗng; dùng migration hoặc xoá volume có chủ đích.

## Cổng host (chỉ bind `127.0.0.1`)

| Cổng | Service | Ghi chú |
|---|---|---|
| 28101 | agent-api | FastAPI + LangChain/LangGraph, `/health`, `/chat`, `/metrics` |
| 28102 | airflow-webserver | UI/API Airflow |
| 28103 | minio | S3 API |
| 28104 | minio | Console |
| 28105 | grafana | Dashboard |
| 28106 | prometheus | Metrics + alert rules |
| 28107 | qdrant | Vector DB, cần header `api-key` |
| 28108 | litellm | Gateway alias `llm`/`embed`, `/mcp` |
| 28109 | langfuse-web | Trace UI/API |
| 28110 | postgres | Bind `127.0.0.1`, phục vụ `make test` đối chiếu SQL trực tiếp |
| 28111 | research-agent | A2A agent card + JSON-RPC |
| 28112 | mcp-data | MCP streamable HTTP `/mcp` |
| 28113 | mcp-knowledge | MCP streamable HTTP `/mcp` |
| 28114 | mcp-actions | MCP streamable HTTP `/mcp` |
| 28115 | connect | Kafka Connect / Debezium REST |
| 28116 | pipeline | FastAPI pipeline Bronze->Gold/docs |

Service nội bộ không publish cổng: `postgres`, `kafka`, `vllm-embedding` (chỉ LiteLLM qua mạng `models`), `sandbox-runner`, `clickhouse`, `redis`, `langfuse-worker`; các container one-shot: `minio-init`, `register-cdc`, `airflow-init`.

## Thành viên và vai trò

| Thành viên | MSSV | Vai chính |
|---|---|---|
| Nguyễn Lê Hải Nam | 2A202603699 | Platform + Observability + Tích hợp/Báo cáo |
| Vũ Văn Hảo | 2A202603419 | Data (Postgres, CDC, lakehouse, Airflow, Qdrant) |
| Đồng Ngọc Phúc | 2A202603399 | Gateway/Tools + Agent (JWT, MCP, A2A, agent-api, sandbox) |

Chi tiết deliverables và thứ tự phối hợp: `CHIA_VIEC.md`.

## Cấu trúc repo

- `docker-compose.yml`: stack 4 profile `core`, `data`, `agents`, `observability`; mạng `core-net`, `agents-net`, `obs-net`, `sandbox-net`, `models`.
- `Makefile`, `scripts/`: env init, tải model, chờ sẵn sàng, verify, chạy test chấp nhận.
- `infra/`: cấu hình LiteLLM, Debezium connector, MinIO bucket init, Postgres init, data contract.
- `services/`: mã nguồn các service tự build (`pipeline`, 3 MCP server, `research-agent`, `sandbox-runner`, `agent-api`).
- `dags/`: Airflow DAGs.
- `observability/`: Prometheus scrape + alert SLO, Grafana provisioning + dashboard `observability/grafana/dashboards/day28-overview.json` (14 panel).
- `tests/ACCEPTANCE.md`, `tests/run_acceptance.py`: mô tả 10 case và bộ chạy do nhóm viết.
- `evidence/`: log/đầu ra thực của CP1–CP7 và 3 lần chạy `make test` (xem `evidence/README.md`).
- `submission/REPORT.md`: báo cáo nhóm theo `REPORT_TEMPLATE.md`.

## Bảo mật và lưu ý vận hành

- Không commit `.env`, `.llm.env`, khóa/token; repo công khai. `init-env.sh` sinh secret >= 24 ký tự, riêng khóa Langfuse đúng định dạng.
- Quyền hạn được kiểm ở backend và kiểm lại ở từng MCP server; viewer không được ghi ERP.
- Trên macOS/Windows không có gVisor `runsc`: `sandbox-runner` dùng `runc` + cờ cứng hoá (`network none`, `read_only`, `cap_drop ALL`, `no-new-privileges`, user 65534, giới hạn pids/RAM/CPU, tmpfs noexec) và ghi rõ trong báo cáo.
- Service `vllm-embedding` dùng máy chủ ONNX nhẹ (`services/embedding-server`, cùng hợp đồng OpenAI `/v1/embeddings`, 384 chiều, alias LiteLLM `embed`) vì `vllm-openai-cpu` cần ~3.5 GiB RAM, vượt 8 GiB cấp cho Docker Desktop tại máy chạy thử; đổi lại bằng image vLLM trên máy >= 12 GiB nếu cần.
- Sandbox mount `/var/run/docker.sock`: rủi ro đã biết, chỉ dùng cho lab đơn người dùng; người gọi không được chọn image/mount/mạng.
- LiteLLM scrape `/metrics/` (có `/` cuối). Alert `PipelineStalled` dùng heartbeat bước `bronze`, không dùng thời điểm publish cuối.
- Xem thêm lỗi thực tế đã gặp trong `TROUBLESHOOTING.md`.
