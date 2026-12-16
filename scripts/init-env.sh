#!/usr/bin/env bash
# Sinh .env từ .env.example nếu chưa có và điền các secret còn trống.
# Không ghi đè giá trị đã tồn tại; không đụng tới .llm.env.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT_DIR/.env}"
EXAMPLE_FILE="$ROOT_DIR/.env.example"

if [[ ! -f "$ENV_FILE" ]]; then
  sed 's/\r$//' "$EXAMPLE_FILE" > "$ENV_FILE"
fi

generate_secret() {
  local key="$1"
  case "$key" in
    LANGFUSE_ENCRYPTION_KEY)
      # Langfuse yêu cầu khoá 256-bit dạng hex (64 ký tự).
      openssl rand -hex 32
      ;;
    LANGFUSE_PUBLIC_KEY)
      printf 'pk-lf-%s' "$(openssl rand -hex 16)"
      ;;
    LANGFUSE_SECRET_KEY)
      printf 'sk-lf-%s' "$(openssl rand -hex 16)"
      ;;
    *)
      # >= 24 ký tự theo yêu cầu đề bài (32 ký tự hex).
      openssl rand -hex 16
      ;;
  esac
}

while IFS='=' read -r key value; do
  [[ -z "$key" || "$key" == \#* ]] && continue
  # LLM_* thuộc .llm.env, không sinh vào .env.
  [[ "$key" == LLM_* ]] && continue

  example_value="$(grep -E "^${key}=" "$EXAMPLE_FILE" | head -n 1 | cut -d= -f2- | sed 's/\r$//' || true)"
  current="$(grep -E "^${key}=" "$ENV_FILE" | head -n 1 | cut -d= -f2- | sed 's/\r$//' || true)"
  if [[ -z "$current" ]]; then
    if [[ -n "$example_value" ]]; then
      secret="$example_value"
    else
      secret="$(generate_secret "$key")"
    fi
    if grep -qE "^${key}=" "$ENV_FILE"; then
      tmp="$(mktemp)"
      awk -v k="$key" -v v="$secret" 'BEGIN{FS=OFS="="} $1==k{$0=k"="v} {print}' "$ENV_FILE" > "$tmp"
      mv "$tmp" "$ENV_FILE"
    else
      printf '%s=%s\n' "$key" "$secret" >> "$ENV_FILE"
    fi
  fi
done < <(sed 's/\r$//' "$EXAMPLE_FILE")

chmod 600 "$ENV_FILE"

# Prometheus đọc token pipeline và api-key Qdrant từ file (không nhúng bí mật vào cấu hình).
mkdir -p "$ROOT_DIR/.work/keys"
PIPELINE_TOKEN_VALUE="$(grep -E '^PIPELINE_TOKEN=' "$ENV_FILE" | head -n 1 | cut -d= -f2- | sed 's/\r$//')"
QDRANT_KEY_VALUE="$(grep -E '^QDRANT_API_KEY=' "$ENV_FILE" | head -n 1 | cut -d= -f2- | sed 's/\r$//')"
LITELLM_MASTER_KEY_VALUE="$(grep -E '^LITELLM_MASTER_KEY=' "$ENV_FILE" | head -n 1 | cut -d= -f2- | sed 's/\r$//')"
umask 077
printf '%s' "$PIPELINE_TOKEN_VALUE" > "$ROOT_DIR/.work/pipeline-token"
printf '%s' "$QDRANT_KEY_VALUE" > "$ROOT_DIR/.work/qdrant-api-key"
printf '%s' "$LITELLM_MASTER_KEY_VALUE" > "$ROOT_DIR/.work/litellm-master-key"
chmod 600 "$ROOT_DIR/.work/pipeline-token" "$ROOT_DIR/.work/qdrant-api-key" "$ROOT_DIR/.work/litellm-master-key"

if [[ -f "$ROOT_DIR/.llm.env" ]]; then
  chmod 600 "$ROOT_DIR/.llm.env"
  if grep -qE '^LLM_API_KEY=.+$' "$ROOT_DIR/.llm.env" && ! grep -qE '^LLM_API_KEY=(your-|changeme|sk-xxx)' "$ROOT_DIR/.llm.env"; then
    echo ".llm.env present (chmod 600)"
  else
    echo "WARNING: .llm.env ton tai nhung LLM_API_KEY co ve trong. Dien key that truoc khi make up." >&2
  fi
else
  echo "NOTE: chua co .llm.env. Tao tu .llm.env.example va dien LLM_API_KEY/LLM_MODEL (chmod 600)." >&2
fi

echo "Environment ready: $ENV_FILE (chmod 600)"
