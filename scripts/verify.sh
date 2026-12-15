#!/usr/bin/env bash
# Kiểm tra nhanh sức khoẻ hạ tầng và các checkpoint cốt lõi.
# Không thay thế bộ test chấp nhận 10 case (make test).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
export COMPOSE_PROFILES="${COMPOSE_PROFILES:-core,data,agents,observability}"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

failures=0
check() {
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then
    echo "PASS $name"
  else
    echo "FAIL $name" >&2
    failures=$((failures + 1))
  fi
}

http_ok() {
  curl -fsS --max-time 5 "$1" >/dev/null
}

check "postgres ready" docker compose -f docker-compose.yml exec -T postgres pg_isready -U "${POSTGRES_ADMIN_USER:-postgres}" -d capstone
check "minio live" http_ok "http://127.0.0.1:28103/minio/health/live"
check "qdrant ready" curl -fsS --max-time 5 -H "api-key: ${QDRANT_API_KEY:-}" "http://127.0.0.1:28107/readyz"
check "qdrant rejects missing api-key" bash -c 'code=$(curl -sS --max-time 5 -o /dev/null -w "%{http_code}" http://127.0.0.1:28107/collections); test "$code" = "401" || test "$code" = "403"'
check "litellm liveliness" http_ok "http://127.0.0.1:28108/health/liveliness"
check "pipeline health" http_ok "http://127.0.0.1:28116/health"
check "mcp-data health" http_ok "http://127.0.0.1:28112/health"
check "mcp-knowledge health" http_ok "http://127.0.0.1:28113/health"
check "mcp-actions health" http_ok "http://127.0.0.1:28114/health"
check "research-agent health" http_ok "http://127.0.0.1:28111/health"
check "agent-api health" http_ok "http://127.0.0.1:28101/health"
check "airflow health" http_ok "http://127.0.0.1:28102/health"
check "connect health" http_ok "http://127.0.0.1:28115/connectors"
check "prometheus health" http_ok "http://127.0.0.1:28106/-/healthy"
check "grafana health" http_ok "http://127.0.0.1:28105/api/health"
check "langfuse health" http_ok "http://127.0.0.1:28109/api/public/health"

if command -v jq >/dev/null 2>&1; then
  up_count="$(curl -fsS --max-time 5 'http://127.0.0.1:28106/api/v1/targets' 2>/dev/null | jq '[.data.activeTargets[] | select(.health=="up")] | length' 2>/dev/null || echo 0)"
  if [[ "${up_count:-0}" -ge 10 ]]; then
    echo "PASS prometheus targets up ($up_count >= 10)"
  else
    echo "FAIL prometheus targets up ($up_count < 10)" >&2
    failures=$((failures + 1))
  fi
else
  echo "SKIP prometheus targets count (jq not installed)"
fi

if (( failures > 0 )); then
  echo "${failures} check(s) failed." >&2
  exit 1
fi
echo "All infrastructure checks passed."
