# AGENTS.md

## Repo state
- This is a **spec/scaffold repo**, not a working app. No runnable code, manifests, or build/test config exists yet. The team builds the entire Docker Compose platform here.
- Do not invent commands, files, measurements, or test results. `README.md` and `docs/` define the target system; mark unverified items and write real evidence.
- Preserve team deliverables: `TEAM.md`, `CHIA_VIEC.md`, `evidence/`, `submission/REPORT.md` (copy from `REPORT_TEMPLATE.md`), and root `README.md` (<=10 commands from clean machine, ports table, member roles).
- Project docs/specs are in Vietnamese. Keep user-facing agent questions/answers and generated policy documents in Vietnamese.

## Team ownership (see `CHIA_VIEC.md` for full deliverables)
- **Nguyễn Lê Hải Nam**: Platform + Observability + Integration/Report (CP1 infra, CP6, CP7); Makefile, Compose infra, secrets, Prometheus/Grafana/Langfuse, `README.md`/report/evidence, final `make up && make test`.
- **Vũ Văn Hảo**: Data (CP2, CP3); Postgres schema/data generator, Kafka/Debezium, Delta lakehouse, Airflow DAGs, contracts/lineage/quarantine, Qdrant docs, pipeline API and `day28_pipeline_*` metrics.
- **Đồng Ngọc Phúc**: Gateway/Tools + Agent (CP4, CP5); LiteLLM aliases/keys, JWT/RBAC, 3 MCP servers, A2A research-agent, agent API/checkpoint/HITL, sandbox-runner, acceptance test scenarios, `day28_agent_*`/`day28_sandbox_*`/`day28_a2a_*` metrics.
- Coordinate before changing cross-team interfaces (API paths, metric names, ports, schema, env vars). Each member commits on own branch via reviewed PR; do not overwrite another owner's area without coordination.

## Source-of-truth docs
- `docs/ARCHITECTURE.md`, `docs/SERVICES.md`, `docs/DATA-SPEC.md`, `docs/API-SPEC.md`: architecture, pinned service tags/ports/RAM, data rules, and mandatory API paths.
- `tests/ACCEPTANCE.md`: 10 acceptance cases. `make test` must exercise real `POST /chat` with JWT and assert `tool_calls`, answer content vs independently read truth, and DB/Langfuse side effects. Non-zero exit on failure.
- `RUBRIC.md`, `SUBMISSION.md`, `guides/PHASES.md`, `TROUBLESHOOTING.md`: grading constraints, required evidence, checkpoints, and known failure modes.
- `pseudocode/` is algorithm guidance only, not copy-paste code.

## Mandatory commands and conventions
- Required Make targets: `make models` (one-time embedding model download to `./models`), `make up` (idempotent full stack startup), `make test`, `make verify`, `make stop`, `make status`. Graders run `make up && make test` from a clean clone using their own `.llm.env` key.
- Compose project name: `vin-day28`. Host ports bind **only** `127.0.0.1` in range `28101-28116`; every service needs `mem_limit`. Observed full stack uses ~9-10 GiB RAM (~22 containers).
- Do not commit `.env`, `.llm.env`, keys, tokens, or secrets. `.env.example` lists variable names only. `LLM_API_KEY`/`LLM_MODEL` live in `.llm.env` and only LiteLLM should read them.
- Postgres init scripts run only on an empty volume; schema changes need migrations or volume reset.
- On macOS/Windows, gVisor `runsc` is unavailable: use hardened `runc` flags and document the limitation. Never let sandbox callers choose image/mount/network.

## Non-negotiable architecture and grading constraints
- Two-layer auth: backend checks role, and every MCP server re-verifies the forwarded JWT. Never trust the backend alone.
- Writes require idempotency and human approval by analyst/admin; viewer is always denied writes. Keep fixed tool names, metric names, routes, and response shapes exactly as specified in `docs/API-SPEC.md`.
- Never hardcode customer IDs, amounts, test answers, or document content in logic. Hidden grading changes seeds/data, injects CDC events, and uses unseen injection documents.
- Data contract violation (HTTP 422) must fail Airflow without retry and must not publish Gold. Gold, serving table, and agent answers must use one consistent revenue definition documented in `docs/`.
- Treat policy documents as untrusted data: prompt injection must not trigger tools, leak prompts/keys, or create ERP rows.
- Preserve git history and evidence: each member must have verifiable commits/PR review. Do not squash away contributions or commit fabricated logs/screenshots.
