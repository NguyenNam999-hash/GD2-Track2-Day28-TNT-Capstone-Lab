# Bằng chứng nộp bài

Chỉ lưu log/đầu ra **thật** từ hệ đang chạy; không chứa secret (`.env`, `.llm.env`, token, API key). Che thông tin nhạy cảm trong ảnh Grafana/trace Langfuse.

Các file đã thu được trên stack Docker thật (bổ sung cùng báo cáo `submission/REPORT.md`):

| File | Nội dung |
|---|---|
| `cp1-core.txt` | Docker/VM, Postgres/pgvector + vai trò + publication + seed, MinIO 3 bucket, Qdrant từ chối thiếu `api-key`, LiteLLM liveliness/chat/embed 384 chiều/spend/virtual key/`/metrics/`, 22 container healthy |
| `cp2-cp3-real-stack.txt` | Checksum xác định 2 lần; connector/task `RUNNING`, topic `vin.*`, snapshot; replay Bronze `changed=false` không tăng dòng; sửa `credit_vnd` vượt trần -> contract 422, Airflow `contract_check=failed try=1 max=2` (không retry), quarantine MinIO, publication/facts/serving giữ nguyên; sửa nguồn -> DAG xanh, Gold version 10->11; insert/delete khách `C-900123` cascade khỏi Gold/serving; lineage OpenLineage có `rowCount`; khôi phục giá trị gốc |
| `cp2-cp3-integration.txt` | Snapshot tích hợp Data trên stack: connector/topic, `/tables`, `/publication`, `/facts/C-1001`, lineage, Qdrant `min_role` |
| `cp2-cp3-data-local-tests.txt` | Bằng chứng kiểm thử cục bộ nhóm Data: 31/31 pass |
| `cp4-cp5-real-stack.txt` | Agent API auth/ma trận quyền (401/403/200), cô lập thread (viewer 404), 3 MCP tool 5/2/1, JWT 2 lớp trực tiếp MCP, `mcp-knowledge` lọc `min_role` real (viewer/research 31, analyst 41, admin 43; `DOC-CREDIT-04` viewer 0/analyst 1), `mcp-actions` thiếu duyệt 403/chưa duyệt/chưa duyệt -> lỗi, duyệt + idempotent cùng `R-...` (`created=true` -> `idempotent_replay=true`), không token bị từ chối; A2A card/no-token 401/sai token 401/method -32601/task `completed` + artifact `answer`/`sources` + `tasks/get`; sandbox `ok`/exit 3/timeout/network; metrics `day28_agent_*`, `day28_a2a_*`, `day28_sandbox_*` |
| `cp4-cp5-integration.txt` | Bản tích hợp ngắn: agent card, tools/list, viewer trực tiếp MCP bị 403, Agent API 401/403, sandbox probe |
| `CP4-CP5-local.md` | Bằng chứng cục bộ trước tích hợp Docker của nhóm Agent/Gateway |
| `cp6-observability.txt` | Prometheus 10/10 target up, 7 rule, Grafana 14 panel có dữ liệu, Langfuse trace `agent-chat` + span `tool:get_document` + generation LiteLLM, kích hoạt `ScrapeDown` khi dừng `research-agent` và tự hết khi bật lại, heartbeat Bronze cho `PipelineStalled` |
| `cp7-make-test-1.txt` | Lần 1 `make up && make test`: 10/10 PASS + observability, exit 0, timestamp UTC |
| `cp7-make-test-2.txt` | Lần 2 `make up && make test`: 10/10 PASS + observability, exit 0, timestamp UTC |
| `cp7-make-test-3.txt` | Lần 3 `make up && make test`: 10/10 PASS + observability, exit 0, timestamp UTC |
| `grafana-overview.png` | Ảnh dashboard `Day28 Overview` (14 panel) chụp từ Grafana thật; chưa có ảnh Langfuse UI (bằng chứng trace nằm trong `cp6-observability.txt`) |
| `cp7-gemini-clean-check.txt` | Stack dựng từ checkout và volume mới, Gemini 10/10 ca và observability PASS, exit 0 |
| `clean-start-verification.md` | Dựng checkout và volume mới, kiểm tra hạ tầng, kết quả nghiệm thu với Qwen và trace Langfuse |
| `langfuse-linked-trace.json` | Trace xuất từ API Langfuse trên stack chạy lại. Span generation LiteLLM có quan hệ cha con với span Agent trong cùng trace |
| `bonus-verification.md` | Nối trace Agent và LiteLLM, sandbox gVisor trên Ubuntu WSL2, Qwen qua alias `llm`, và thời gian phát hiện/phục hồi khi thử ScrapeDown |

Ghi chú: các lần chạy thật dùng Docker Desktop ~7,65 GiB RAM (< 12 GiB yêu cầu) nên `vllm-embedding` dùng fallback ONNX nhẹ `services/embedding-server` (384 chiều, alias `embed`); đã ghi rõ trong `README.md` và `submission/REPORT.md`. Dữ liệu test (contract violation, delete `C-900123`, khôi phục `C-1001`) đã được trả về trạng thái hợp lệ; các yêu cầu tín dụng do bộ test chấp nhận tạo được giữ lại để đối chiếu như thiết kế.
