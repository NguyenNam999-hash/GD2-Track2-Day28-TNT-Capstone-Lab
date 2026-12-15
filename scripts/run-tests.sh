#!/usr/bin/env bash
# Chạy bộ test chấp nhận (kịch bản do nhóm viết trong tests/run_acceptance.py).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -n "${TEST_CMD:-}" ]]; then
  exec bash -lc "$TEST_CMD"
fi

if [[ -f tests/run_acceptance.py ]]; then
  exec "${PYTHON:-python3}" tests/run_acceptance.py "$@"
fi

echo "ERROR: tests/run_acceptance.py chua ton tai. Xem tests/ACCEPTANCE.md va CHIA_VIEC.md (dong Ngoc Phuc)." >&2
exit 1
