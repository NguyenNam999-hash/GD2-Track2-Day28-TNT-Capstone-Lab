#!/usr/bin/env bash
# Chạy bộ test chấp nhận (kịch bản do nhóm viết trong tests/run_acceptance.py).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

export COMPOSE_PROFILES="${COMPOSE_PROFILES:-core,data,agents,observability}"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source <(sed 's/\r$//' .env)
  set +a
fi

if [[ -n "${TEST_CMD:-}" ]]; then
  exec bash -lc "$TEST_CMD"
fi

if [[ ! -f tests/run_acceptance.py ]]; then
  echo "ERROR: tests/run_acceptance.py chua ton tai. Xem tests/ACCEPTANCE.md va CHIA_VIEC.md (dong Ngoc Phuc)." >&2
  exit 1
fi

export ANALYST_PASSWORD VIEWER_PASSWORD
export LANGFUSE_PUBLIC_URL="${LANGFUSE_PUBLIC_URL:-http://127.0.0.1:28109}"
export ACCEPTANCE_DATABASE_URL="${ACCEPTANCE_DATABASE_URL:-postgresql://agent_app:${APP_DB_PASSWORD}@127.0.0.1:28110/capstone}"

if [[ -f .work/keys/agent-api.env ]]; then
  set -a
  # shellcheck disable=SC1091
  . .work/keys/agent-api.env
  set +a
fi

PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import httpx, psycopg' >/dev/null 2>&1; then
  VENV="$ROOT_DIR/.work/acceptance-venv"
  if [[ ! -x "$VENV/bin/python" ]]; then
    "$PYTHON" -m venv "$VENV"
  fi
  "$VENV/bin/pip" install --quiet --disable-pip-version-check "httpx==0.29.0" "psycopg[binary]==3.3.10"
  PYTHON="$VENV/bin/python"
fi

exec "$PYTHON" tests/run_acceptance.py "$@"
