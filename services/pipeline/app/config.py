from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        raise RuntimeError(f"thiếu biến môi trường {name}")
    return val or ""


@dataclass
class Settings:
    # bearer cho API
    pipeline_token: str = field(default_factory=lambda: _env("PIPELINE_TOKEN", required=True))
    # lake: "s3://lake" (MinIO) hoặc đường dẫn thư mục cục bộ (dùng cho test)
    lake_uri: str = field(default_factory=lambda: _env("LAKE_URI", "s3://lake"))
    s3_endpoint: str = field(default_factory=lambda: _env("MINIO_ENDPOINT", "http://minio:9000"))
    s3_user: str = field(default_factory=lambda: _env("MINIO_ROOT_USER", "minio"))
    s3_password: str = field(default_factory=lambda: _env("MINIO_ROOT_PASSWORD"))
    # Kafka
    kafka_bootstrap: str = field(default_factory=lambda: _env("KAFKA_BOOTSTRAP", "kafka:9092"))
    bronze_max_records: int = field(default_factory=lambda: int(_env("BRONZE_MAX_RECORDS", "50000")))
    # Postgres (vai trò ingest, db capstone)
    pg_host: str = field(default_factory=lambda: _env("PGHOST", "postgres"))
    pg_port: str = field(default_factory=lambda: _env("PGPORT", "5432"))
    pg_db: str = field(default_factory=lambda: _env("PGDATABASE", "capstone"))
    pg_user: str = field(default_factory=lambda: _env("PGUSER", "ingest"))
    pg_password: str = field(default_factory=lambda: _env("INGEST_DB_PASSWORD"))
    # tài liệu + Qdrant + embedding
    docs_dir: str = field(default_factory=lambda: _env("DOCS_DIR", "/data/documents"))
    contracts_dir: str = field(default_factory=lambda: _env("CONTRACTS_DIR", "/app/contracts"))
    qdrant_url: str = field(default_factory=lambda: _env("QDRANT_URL", "http://qdrant:6333"))
    qdrant_api_key: str = field(default_factory=lambda: _env("QDRANT_API_KEY"))
    qdrant_collection: str = field(default_factory=lambda: _env("QDRANT_COLLECTION", "docs"))
    litellm_url: str = field(default_factory=lambda: _env("LITELLM_URL", "http://litellm:4000"))
    embed_api_key: str = field(default_factory=lambda: _env("PIPELINE_LITELLM_KEY"))
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "embed"))
    embed_dim: int = field(default_factory=lambda: int(_env("EMBED_DIM", "384")))
    embed_batch: int = field(default_factory=lambda: int(_env("EMBED_BATCH", "16")))

    @property
    def is_s3(self) -> bool:
        return self.lake_uri.startswith("s3://")
