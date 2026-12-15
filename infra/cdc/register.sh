#!/bin/sh
# Đăng ký (hoặc cập nhật) connector Debezium cho Postgres. Idempotent, chạy một lần rồi thoát mã 0
# khi connector và task ở trạng thái RUNNING; thoát khác 0 nếu quá thời gian chờ.
set -eu

CONNECT_URL="${CONNECT_URL:-http://connect:8083}"
NAME="${CONNECTOR_NAME:-day28-postgres}"
WAIT_SECONDS="${WAIT_SECONDS:-240}"
: "${CDC_PASSWORD:?CDC_PASSWORD chưa đặt}"

log() { echo "[register-cdc] $*"; }

deadline=$(( $(date +%s) + WAIT_SECONDS ))
log "chờ Kafka Connect tại ${CONNECT_URL} ..."
until curl -fsS "${CONNECT_URL}/connectors" >/dev/null 2>&1; do
  [ "$(date +%s)" -lt "$deadline" ] || { log "HẾT GIỜ: Kafka Connect chưa sẵn sàng"; exit 1; }
  sleep 3
done

CONFIG=$(cat <<JSON
{
  "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
  "plugin.name": "pgoutput",
  "database.hostname": "${PGHOST:-postgres}",
  "database.port": "${PGPORT:-5432}",
  "database.user": "cdc",
  "database.password": "${CDC_PASSWORD}",
  "database.dbname": "${PGDATABASE:-capstone}",
  "topic.prefix": "vin",
  "schema.include.list": "crm,erp",
  "table.include.list": "crm.accounts,erp.orders,erp.credit_requests",
  "publication.name": "day28_publication",
  "publication.autocreate.mode": "disabled",
  "slot.name": "day28_slot",
  "snapshot.mode": "initial",
  "tombstones.on.delete": "true",
  "decimal.handling.mode": "string",
  "key.converter": "org.apache.kafka.connect.json.JsonConverter",
  "key.converter.schemas.enable": "false",
  "value.converter": "org.apache.kafka.connect.json.JsonConverter",
  "value.converter.schemas.enable": "false",
  "topic.creation.default.replication.factor": "1",
  "topic.creation.default.partitions": "1"
}
JSON
)

# PUT /connectors/<name>/config tạo mới hoặc cập nhật -> chạy lại không lỗi.
log "đăng ký connector ${NAME}"
code=$(curl -sS -o /tmp/register.out -w '%{http_code}' -X PUT \
  -H 'Content-Type: application/json' --data "${CONFIG}" \
  "${CONNECT_URL}/connectors/${NAME}/config")
case "$code" in
  200|201) log "đã áp dụng cấu hình (HTTP ${code})" ;;
  *) log "LỖI HTTP ${code}: $(cat /tmp/register.out)"; exit 1 ;;
esac

log "chờ connector và task RUNNING ..."
while :; do
  status=$(curl -fsS "${CONNECT_URL}/connectors/${NAME}/status" 2>/dev/null || true)
  conn=$(printf '%s' "$status" | tr -d ' \n' | sed -n 's/.*"connector":{"state":"\([A-Z]*\)".*/\1/p')
  tasks_running=$(printf '%s' "$status" | tr -d ' \n' | grep -o '"state":"RUNNING"' | wc -l)
  tasks_failed=$(printf '%s' "$status" | tr -d ' \n' | grep -o '"state":"FAILED"' | wc -l)
  if [ "$tasks_failed" -gt 0 ]; then
    log "LỖI: connector/task FAILED: ${status}"; exit 1
  fi
  # 1 (connector) + >=1 (task) RUNNING
  if [ "$conn" = "RUNNING" ] && [ "$tasks_running" -ge 2 ]; then
    log "OK: ${NAME} RUNNING"; exit 0
  fi
  [ "$(date +%s)" -lt "$deadline" ] || { log "HẾT GIỜ: ${status}"; exit 1; }
  sleep 3
done
