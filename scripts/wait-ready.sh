#!/usr/bin/env bash
# Chờ các container sẵn sàng mà không dùng `docker compose up --wait`
# (service one-shot thoát mã 0 sẽ làm --wait treo).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

COMPOSE="${COMPOSE:-docker compose}"
COMPOSE_FILES="${COMPOSE_FILES:--f docker-compose.yml}"
TIMEOUT="${READY_TIMEOUT:-900}"
INTERVAL="${READY_INTERVAL:-3}"

LONG_SERVICES=(
  postgres kafka connect minio qdrant airflow-webserver airflow-scheduler
  pipeline vllm-embedding litellm mcp-data mcp-knowledge mcp-actions
  research-agent sandbox-runner agent-api clickhouse redis
  langfuse-web langfuse-worker prometheus grafana
)
ONESHOT_SERVICES=(minio-init seed-data register-cdc airflow-init)

deadline=$(( $(date +%s) + TIMEOUT ))

inspect_field() {
  local cid="$1" fmt="$2"
  docker inspect --format "$fmt" "$cid" 2>/dev/null || true
}

wait_oneshot() {
  local svc="$1"
  while :; do
    local cid status code
    cid="$($COMPOSE $COMPOSE_FILES ps -aq "$svc" 2>/dev/null | head -n1 || true)"
    if [[ -n "$cid" ]]; then
      status="$(inspect_field "$cid" '{{.State.Status}}')"
      code="$(inspect_field "$cid" '{{.State.ExitCode}}')"
      if [[ "$status" == "exited" ]]; then
        if [[ "$code" == "0" ]]; then
          echo "ok   $svc (one-shot exit 0)"
          return 0
        fi
        echo "FAIL $svc exited with code $code" >&2
        $COMPOSE $COMPOSE_FILES logs --tail=80 "$svc" >&2 || true
        return 1
      fi
    fi
    if (( $(date +%s) >= deadline )); then
      echo "TIMEOUT waiting for one-shot $svc" >&2
      return 1
    fi
    sleep "$INTERVAL"
  done
}

wait_service() {
  local svc="$1"
  while :; do
    local cid status health
    cid="$($COMPOSE $COMPOSE_FILES ps -q "$svc" 2>/dev/null | head -n1 || true)"
    if [[ -n "$cid" ]]; then
      status="$(inspect_field "$cid" '{{.State.Status}}')"
      health="$(inspect_field "$cid" '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}')"
      if [[ "$health" == "healthy" ]]; then
        echo "ok   $svc (healthy)"
        return 0
      fi
      if [[ "$health" == "none" && "$status" == "running" ]]; then
        echo "ok   $svc (running)"
        return 0
      fi
      if [[ "$status" == "exited" || "$status" == "dead" ]]; then
        echo "FAIL $svc status=$status health=$health" >&2
        $COMPOSE $COMPOSE_FILES logs --tail=80 "$svc" >&2 || true
        return 1
      fi
    fi
    if (( $(date +%s) >= deadline )); then
      echo "TIMEOUT waiting for $svc (health=${health:-unknown}, status=${status:-unknown})" >&2
      $COMPOSE $COMPOSE_FILES logs --tail=80 "$svc" >&2 || true
      return 1
    fi
    sleep "$INTERVAL"
  done
}

for svc in "${ONESHOT_SERVICES[@]}"; do
  wait_oneshot "$svc"
done

for svc in "${LONG_SERVICES[@]}"; do
  wait_service "$svc"
done

echo "All services are ready."
