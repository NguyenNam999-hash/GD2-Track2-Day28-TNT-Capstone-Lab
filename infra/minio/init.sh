#!/bin/sh
set -eu

MC_ALIAS="local"
MINIO_URL="http://minio:9000"

echo "Waiting for MinIO..."
until mc alias set "$MC_ALIAS" "$MINIO_URL" "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null 2>&1; do
  sleep 2
done

for bucket in lake artifacts langfuse; do
  mc mb --ignore-existing "$MC_ALIAS/$bucket"
done

echo "MinIO buckets ready: lake artifacts langfuse"
