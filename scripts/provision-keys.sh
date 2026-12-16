#!/usr/bin/env bash
# Cấp virtual key LiteLLM riêng cho từng service (idempotent) và restart consumer để nạp key.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

read -r -a COMPOSE_CMD <<< "${COMPOSE:-docker compose}"
export COMPOSE_PROFILES="${COMPOSE_PROFILES:-core,data,agents,observability}"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source <(sed 's/\r$//' .env)
  set +a
fi

mkdir -p .work/keys
KEY_DIR="$ROOT_DIR/.work/keys"
LITELLM_URL_LOCAL="${LITELLM_URL_LOCAL:-http://127.0.0.1:28108}"
TIMEOUT="${KEYS_READY_TIMEOUT:-900}"
deadline=$(( $(date +%s) + TIMEOUT ))

wait_http() {
  local url="$1"
  while :; do
    if curl -fsS --max-time 3 "$url" >/dev/null 2>&1; then
      return 0
    fi
    if (( $(date +%s) >= deadline )); then
      echo "TIMEOUT waiting for $url" >&2
      return 1
    fi
    sleep 3
  done
}

echo "Waiting for LiteLLM and MCP servers before provisioning virtual keys..."
wait_http "$LITELLM_URL_LOCAL/health/liveliness"
wait_http "http://127.0.0.1:28112/health"
wait_http "http://127.0.0.1:28113/health"
wait_http "http://127.0.0.1:28114/health"

created=0
for svc in agent-api research-agent mcp-knowledge pipeline; do
  attempt=0
  until output="$(MSYS2_ARG_CONV_EXCL=/keys/ "${COMPOSE_CMD[@]}" --profile tools run --rm --no-deps init-keys "$svc" "/keys/$svc.env")"; do
    attempt=$((attempt + 1))
    if (( attempt >= 5 )); then
      echo "FAILED to provision key for $svc" >&2
      exit 1
    fi
    sleep 5
  done
  printf '%s\n' "$output"
  if grep -qFx "key changed: $svc" <<< "$output"; then
    created=1
  fi
done

if (( created == 1 )); then
  echo "Restarting consumers to load virtual keys..."
  "${COMPOSE_CMD[@]}" restart mcp-knowledge research-agent agent-api pipeline >/dev/null
fi
echo "Virtual keys ready in $KEY_DIR"
