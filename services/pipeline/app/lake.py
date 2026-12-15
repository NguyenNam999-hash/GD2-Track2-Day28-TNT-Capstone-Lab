"""Truy cập lake: object JSON (manifest/lineage/contract/state) và bảng Delta.

Hai chế độ: `s3://bucket` (MinIO) cho vận hành thật, hoặc thư mục cục bộ cho test.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pyarrow as pa
from deltalake import DeltaTable, write_deltalake

from .config import Settings


class Lake:
    def __init__(self, settings: Settings):
        self.s = settings
        self.base = settings.lake_uri.rstrip("/")
        self._client = None
        if settings.is_s3:
            import boto3
            from botocore.config import Config
            self.bucket = self.base[len("s3://"):].split("/", 1)[0]
            self.prefix = self.base[len("s3://") + len(self.bucket):].strip("/")
            self._client = boto3.client(
                "s3", endpoint_url=settings.s3_endpoint,
                aws_access_key_id=settings.s3_user, aws_secret_access_key=settings.s3_password,
                region_name="us-east-1", config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5}))
            self.storage_options: dict[str, str] | None = {
                "AWS_ACCESS_KEY_ID": settings.s3_user,
                "AWS_SECRET_ACCESS_KEY": settings.s3_password,
                "AWS_ENDPOINT_URL": settings.s3_endpoint,
                "AWS_REGION": "us-east-1",
                "AWS_ALLOW_HTTP": "true" if settings.s3_endpoint.startswith("http://") else "false",
                # một người ghi duy nhất (khóa trong tiến trình + max_active_runs=1) nên cho phép rename không an toàn
                "AWS_S3_ALLOW_UNSAFE_RENAME": "true",
            }
        else:
            self.root = Path(self.base)
            self.root.mkdir(parents=True, exist_ok=True)
            self.storage_options = None

    # ---- object JSON ----
    def _key(self, key: str) -> str:
        return f"{self.prefix}/{key}".lstrip("/") if self._client else key

    def put_json(self, key: str, obj: Any) -> None:
        body = json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode()
        if self._client:
            self._client.put_object(Bucket=self.bucket, Key=self._key(key), Body=body,
                                    ContentType="application/json")
        else:
            path = self.root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)

    def get_json(self, key: str) -> Any | None:
        if self._client:
            try:
                return json.loads(self._client.get_object(Bucket=self.bucket, Key=self._key(key))["Body"].read())
            except self._client.exceptions.NoSuchKey:
                return None
        path = self.root / key
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def list_keys(self, prefix: str) -> list[str]:
        """Danh sách khóa (tương đối so với lake) dưới prefix, sắp xếp tăng dần."""
        out: list[str] = []
        if self._client:
            strip = f"{self.prefix}/" if self.prefix else ""
            for page in self._client.get_paginator("list_objects_v2").paginate(
                    Bucket=self.bucket, Prefix=self._key(prefix)):
                out += [o["Key"][len(strip):] for o in page.get("Contents", [])]
        else:
            base = self.root / prefix
            if base.exists():
                out = [p.relative_to(self.root).as_posix() for p in base.rglob("*") if p.is_file()]
        return sorted(out)

    # ---- bảng Delta ----
    def uri(self, table: str) -> str:
        return f"{self.base}/{table}"

    def version(self, table: str) -> int | None:
        try:
            return DeltaTable(self.uri(table), storage_options=self.storage_options).version()
        except Exception as exc:  # noqa: BLE001 - bảng chưa tồn tại
            if _is_missing(exc):
                return None
            raise

    def read(self, table: str, version: int | None = None) -> pa.Table | None:
        try:
            dt = DeltaTable(self.uri(table), version=version, storage_options=self.storage_options)
        except Exception as exc:  # noqa: BLE001
            if _is_missing(exc):
                return None
            raise
        return dt.to_pyarrow_dataset().to_table()

    def append(self, table: str, data: pa.Table) -> int:
        write_deltalake(self.uri(table), data, mode="append", storage_options=self.storage_options)
        return self.version(table)  # type: ignore[return-value]

    def overwrite(self, table: str, data: pa.Table) -> int:
        write_deltalake(self.uri(table), data, mode="overwrite", schema_mode="overwrite",
                        storage_options=self.storage_options)
        return self.version(table)  # type: ignore[return-value]

    def write_if_changed(self, table: str, data: pa.Table, sort_by: list[str]) -> tuple[bool, int]:
        """Ghi đè bảng chỉ khi nội dung khác bản hiện tại -> chạy lại không tạo version mới."""
        data = data.sort_by([(c, "ascending") for c in sort_by])
        current = self.read(table)
        if current is not None:
            current = current.sort_by([(c, "ascending") for c in sort_by])
            if current.schema.names == data.schema.names and current.cast(data.schema).equals(data):
                return False, self.version(table)  # type: ignore[return-value]
        return True, self.overwrite(table, data)


def _is_missing(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(t in text for t in ("not a delta table", "notatable", "no such file", "not found",
                                   "nosuchkey", "does not exist", "no files in log", "no log files",
                                   "no table version found", "tablenotfound", "table version"))
