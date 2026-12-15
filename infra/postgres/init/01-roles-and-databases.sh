#!/bin/bash
# Chạy MỘT LẦN khi volume Postgres rỗng (docker-entrypoint-initdb.d). Muốn chạy lại: xóa volume.
# Tạo vai trò tối thiểu quyền và các database phụ. Mật khẩu lấy từ biến môi trường của container postgres.
set -euo pipefail

: "${CDC_PASSWORD:?}" "${INGEST_DB_PASSWORD:?}" "${APP_DB_PASSWORD:?}" "${AIRFLOW_DB_PASSWORD:?}"
: "${LITELLM_DB_PASSWORD:?}" "${LANGFUSE_DB_PASSWORD:?}" "${AGENT_DB_PASSWORD:?}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v cdc_pw="$CDC_PASSWORD" -v ingest_pw="$INGEST_DB_PASSWORD" -v app_pw="$APP_DB_PASSWORD" \
  -v airflow_pw="$AIRFLOW_DB_PASSWORD" -v litellm_pw="$LITELLM_DB_PASSWORD" \
  -v langfuse_pw="$LANGFUSE_DB_PASSWORD" -v agent_pw="$AGENT_DB_PASSWORD" <<'SQL'
-- Vai trò đăng nhập, không có quyền superuser/createdb/createrole.
CREATE ROLE cdc         LOGIN REPLICATION PASSWORD :'cdc_pw';       -- Debezium: đọc WAL + SELECT nguồn
CREATE ROLE ingest      LOGIN PASSWORD :'ingest_pw';                -- pipeline: ghi serving.*
CREATE ROLE agent_app   LOGIN PASSWORD :'app_pw';                   -- MCP/agent: đọc CRM/ERP/serving, chỉ INSERT credit_requests
CREATE ROLE airflow     LOGIN PASSWORD :'airflow_pw';
CREATE ROLE litellm     LOGIN PASSWORD :'litellm_pw';
CREATE ROLE langfuse    LOGIN PASSWORD :'langfuse_pw';
CREATE ROLE agent_state LOGIN PASSWORD :'agent_pw';                 -- checkpoint LangGraph (db agent)

CREATE DATABASE airflow  OWNER airflow;
CREATE DATABASE litellm  OWNER litellm;
CREATE DATABASE langfuse OWNER langfuse;
CREATE DATABASE agent    OWNER agent_state;

-- Không cho vai trò lạ kết nối vào db capstone theo mặc định.
REVOKE CONNECT ON DATABASE capstone FROM PUBLIC;
GRANT  CONNECT ON DATABASE capstone TO cdc, ingest, agent_app;
SQL
