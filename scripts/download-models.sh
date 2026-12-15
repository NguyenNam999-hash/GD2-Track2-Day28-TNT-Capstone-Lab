#!/usr/bin/env bash
# Tải mô hình embedding 384 chiều vào ./models (idempotent, chỉ tải một lần).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_ID="${EMBEDDING_MODEL_ID:-sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2}"
DEST="$ROOT_DIR/models/$(basename "$MODEL_ID")"

if [[ -f "$DEST/config.json" && -f "$DEST/tokenizer_config.json" ]]; then
  echo "Embedding model already present: $DEST"
  exit 0
fi

mkdir -p "$DEST" "$ROOT_DIR/.work"

if command -v huggingface-cli >/dev/null 2>&1; then
  huggingface-cli download "$MODEL_ID" --local-dir "$DEST"
  exit 0
fi

VENV="$ROOT_DIR/.work/model-download-venv"
if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install --quiet --disable-pip-version-check "huggingface_hub>=0.24"
HF_MODEL_ID="$MODEL_ID" HF_DEST="$DEST" "$VENV/bin/python" - <<'PY'
import os
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id=os.environ["HF_MODEL_ID"],
    local_dir=os.environ["HF_DEST"],
    local_dir_use_symlinks=False,
)
PY
echo "Embedding model downloaded: $DEST"
