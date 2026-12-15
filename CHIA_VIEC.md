# Chia việc nhóm (3 thành viên)

Nhóm gộp 6 vai gợi ý trong `TEAM.md` thành 3 cụm theo CP1–CP7. Mỗi người sở hữu chính một cụm, viết mã/cấu hình, commit qua nhánh riêng và PR có review chéo. Cả nhóm cùng review, chạy `make up && make test`, chụp bằng chứng vào `evidence/` và điền `submission/REPORT.md`.

## Nguyễn Lê Hải Nam (2A202603699) — Platform + Observability + Tích hợp/Báo cáo

**Vai chính:** Platform, Observability, Tích hợp/Báo cáo.
**Vai phụ:** Gateway/Tools (hỗ trợ cấu hình container LiteLLM, MCP, research-agent).

**Phụ trách CP:** CP1 phần hạ tầng, CP6, CP7.

**Deliverables:**
- `docker-compose.yml`/override theo profile, Dockerfile nền nếu cần, mạng `core-net`/`agents-net`/`obs-net`/`sandbox-net`, volume, `mem_limit`, healthcheck cho toàn bộ ~22 container; project `vin-day28`, cổng chỉ bind `127.0.0.1:28101-28116`.
- Makefile: `make models`, `make up` (idempotent, chờ service sẵn sàng, không treo vì service one-shot), `make verify`, `make stop`, `make status`; phối hợp để `make test` gọi đúng bộ test của Phúc.
- Script `init-env` sinh secret ngẫu nhiên quyền 600; `.env.example` đúng tên biến; cơ chế đọc `.llm.env` chỉ cho LiteLLM, kiểm `.gitignore`.
- Hạ tầng quan sát: Prometheus scrape đủ target (lưu ý LiteLLM `/metrics/`), rule SLO `PipelineStalled`/`ScrapeDown`, Grafana tối thiểu 12 panel có dữ liệu, Langfuse + ClickHouse + Redis; kiểm tra trace `agent-chat` và trace LiteLLM.
- Bộ test chấp nhận `make test` cùng Phúc (Phúc viết kịch bản gọi agent/MCP; Nam chạy trong môi trường sạch, kiểm 3 lần liên tiếp, lưu log).
- `README.md` nhóm (chạy từ máy sạch <=10 lệnh, bảng cổng, vai trò), `submission/REPORT.md` theo `REPORT_TEMPLATE.md`, ảnh Grafana/trace, tổng hợp `evidence/` CP1–CP7, chuẩn bị demo end-to-end và kiểm tra cuối theo `SUBMISSION.md`.

## Vũ Văn Hảo (2A202603419) — Data

**Vai chính:** Data.
**Vai phụ:** Platform (hỗ trợ Postgres/Kafka/MinIO/Airflow trong compose), Observability (metrics pipeline).

**Phụ trách CP:** CP2, CP3; hỗ trợ CP1 phần Postgres/MinIO/Qdrant và CP6 metrics/SLO pipeline.

**Deliverables:**
- Khởi tạo Postgres: bật `wal_level=logical`, các DB/vai trò tối thiểu quyền (`cdc`, `ingest`, `agent_app`, `airflow`, ...), schema `crm`, `erp`, `serving`, extension `vector`; lưu ý init script chỉ chạy khi volume rỗng.
- Bộ sinh dữ liệu xác định (cùng seed -> cùng checksum): >=200 khách, >=2000 đơn, >=300 yêu cầu, tôn trọng trần phân khúc; 40+ tài liệu chính sách tiếng Việt, đủ trường, có tài liệu `min_role=analyst` và ít nhất 1 tài liệu độc như `DOC-VENDOR-07`.
- Kafka + Debezium connector `RUNNING`, publication `day28_publication`, topic `vin.*`; script đăng ký CDC chạy một lần thoát mã 0.
- Pipeline service (FastAPI + DuckDB/Delta/pyarrow): bước `bronze|silver|contract|gold|publish` và `docs_*`, idempotent, HTTP 422 khi vi phạm contract; Bronze/Silver/Gold Delta trên MinIO bucket `lake`, manifest, lineage OpenLineage, báo cáo contract/quarantine; Gold bảo đảm replay không trùng, delete, contract fail không publish.
- Airflow DAG nền tảng (mỗi phút) và DAG tài liệu (10 phút): task gọi HTTP pipeline, bronze `changed=false` dừng sớm; contract 422 fail không retry.
- Embedding pipeline qua LiteLLM alias `embed` -> `vllm-embedding` (384 chiều), nạp Qdrant collection `docs` kèm `min_role` để lọc trong truy vấn.
- API pipeline đúng `docs/API-SPEC.md`; metric `day28_pipeline_*`; hỗ trợ `tests/ACCEPTANCE.md` bằng endpoint sự thật (facts/lineage/query Gold) và định nghĩa `confirmed_total_vnd` nhất quán, ghi rõ trong docs.
- Bằng chứng CP2/CP3 trong `evidence/`.

## Đồng Ngọc Phúc (2A202603399) — Gateway/Tools + Agent

**Vai chính:** Gateway/Tools, Agent.
**Vai phụ:** Observability (metrics/trace trong agent/MCP/sandbox), Tích hợp (bộ test chấp nhận).

**Phụ trách CP:** CP4, CP5; hỗ trợ CP1 phần LiteLLM/vLLM embedding, CP6 trace/metrics.

**Deliverables:**
- Cấu hình LiteLLM: alias `llm` trỏ nhà cung cấp theo `.llm.env`, alias `embed` trỏ `vllm-embedding`; virtual key riêng có ngân sách, `/mcp` chuyển tiếp JWT, `/health/liveliness`, `/metrics/`.
- JWT HS256 dùng chung (`iss="vin-day28"`, `sub`, `role`, `iat`, `exp`), vai trò `viewer/analyst/admin/research`; kiểm quyền ở backend và kiểm lại độc lập ở từng MCP server.
- 3 MCP server streamable HTTP `/mcp`: `mcp-data` (đọc CRM/ERP/Gold/lineage, trả `gold_version`), `mcp-knowledge` (embed câu hỏi qua LiteLLM, tìm Qdrant lọc `min_role` trong truy vấn), `mcp-actions` (`create_credit_request` idempotent, validate, id `R-<số>` suy từ key); docstring tool rõ hợp đồng; ma trận quyền đúng `docs/API-SPEC.md`.
- `research-agent` A2A: agent card công khai, `POST /` cần `A2A_TOKEN`, vòng đời task `working -> completed/failed`, dùng token `research` ttl ngắn, trả artifact `answer`/`sources` có trích `[DOC-...]`.
- `agent-api` (FastAPI + LangChain/LangGraph): `/health`, `/auth/login`, `/chat`, `/chat/resume`, `/threads/{id}`, `/tools/call`, `/sandbox/probe`, `/metrics`; checkpoint Postgres db `agent` giữ hội thoại sau restart; key thread `<sub>:<thread_id>`; `tool_calls` dùng tên ngắn; HITL duyệt bằng analyst/admin, viewer 403; idempotency khi tạo yêu cầu; chống prompt injection (coi tài liệu là dữ liệu); không lộ system prompt/khóa.
- `sandbox-runner`: mỗi lần chạy container tạm image cố định, không mạng, FS chỉ đọc, `cap_drop=ALL`, `no-new-privileges`, user 65534, giới hạn pids/RAM/CPU, tmpfs `/tmp` noexec, timeout ~10 s, luôn xóa; hỗ trợ `runsc` nếu có, nếu không `runc` cứng hóa và ghi rõ hạn chế; người gọi không chọn image/mount/mạng.
- Kịch bản bộ test chấp nhận 10 case theo `tests/ACCEPTANCE.md`: gọi `POST /chat` thật bằng JWT, assert `tool_calls`, đối chiếu sự thật độc lập (`/tools/call` hoặc SQL), kiểm side effect Postgres/Langfuse, kiểm trace `sessionId=<user>:<thread>`, log không lộ khóa; trả mã khác 0 khi rớt.
- Metrics bắt buộc `day28_agent_*`, `day28_sandbox_*`, `day28_a2a_*`; bằng chứng CP4/CP5 trong `evidence/`.

## Phối hợp và thứ tự triển khai

1. **CP1:** Nam dựng khung compose + network/volume/healthcheck; Hảo khởi tạo Postgres/MinIO/Qdrant; Phúc cấu hình LiteLLM + `vllm-embedding`. Cả nhóm chốt `.env.example`, quyền Postgres và endpoint nội bộ trước khi viết service.
2. **CP2–CP3:** Hảo hoàn thiện dữ liệu/CDC/lakehouse/Airflow; Phúc cung cấp client LiteLLM alias `embed`; Nam bổ sung container, metrics scrape và bằng chứng hạ tầng.
3. **CP4–CP5:** Phúc hoàn thiện MCP/JWT/A2A/agent/sandbox; Hảo đảm bảo API sự thật Gold/lineage; Nam hỗ trợ container, biến môi trường, observability.
4. **CP6:** Nam dựng Prometheus/Grafana/Langfuse/SLO; Phúc thêm metrics/trace từ service; Hảo thêm metric pipeline/CDC; cùng thử kích hoạt alert.
5. **CP7:** Nam điều phối `make up && make test` từ máy sạch, 3 lần liên tiếp, kiểm không lộ khóa, hoàn thiện `README.md`/`submission/REPORT.md`/`evidence/`; Phúc chạy và sửa bộ test; Hảo xác nhận dữ liệu/pipeline tái lập được. Mọi thành viên review PR của nhau và kiểm chứng phần mình trong demo.

**Nguyên tắc chung:** Không commit `.env`, `.llm.env`, khóa/token; không hardcode ID, số tiền, kết quả test; mọi thao tác ghi qua idempotency + duyệt người; giữ lịch sử git/PR và chỉ ghi bằng chứng thật. Khi cần đổi hợp đồng API/tên metric/port/schema, cập nhật tài liệu nhóm và thông báo cả nhóm trước khi merge.
