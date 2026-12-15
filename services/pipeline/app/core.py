"""Ngữ cảnh dùng chung của các bước pipeline và bước hợp đồng dữ liệu (dùng cho cả CDC lẫn tài liệu)."""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import duckdb
import pyarrow as pa

from . import metrics
from .config import Settings
from .contracts import load_contract, run_contract
from .errors import ContractViolation, PreconditionFailed
from .kafka_source import EventSource
from .lake import Lake
from .lineage import Lineage


def to_arrow(result) -> pa.Table:
    """Kết quả DuckDB -> Arrow (tên hàm đổi giữa duckdb 1.x và 2.x)."""
    fn = getattr(result, "to_arrow_table", None) or result.fetch_arrow_table
    return fn()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Pipeline:
    def __init__(self, settings: Settings, lake: Lake | None = None,
                 source_factory: Callable[[], EventSource] | None = None,
                 pg_connect: Callable | None = None, embedder: Callable | None = None,
                 qdrant=None):
        self.settings = settings
        self.lake = lake or Lake(settings)
        self.lineage = Lineage(self.lake)
        self._source_factory = source_factory
        self._pg_connect = pg_connect
        self._embedder = embedder
        self._qdrant = qdrant
        self.lock = threading.Lock()  # một người ghi lake tại một thời điểm

    # ---- phụ thuộc ngoài (tạo lười để test thay thế được) ----
    def source(self) -> EventSource:
        if self._source_factory:
            return self._source_factory()
        from .kafka_source import KafkaSource
        return KafkaSource(self.settings.kafka_bootstrap)

    def pg(self):
        if self._pg_connect:
            return self._pg_connect()
        import psycopg
        s = self.settings
        return psycopg.connect(host=s.pg_host, port=s.pg_port, dbname=s.pg_db, user=s.pg_user,
                               password=s.pg_password, connect_timeout=10)

    # ---- hợp đồng dữ liệu ----
    def contract_step(self, *, step: str, spec_file: str, state_key: str, views: dict[str, pa.Table | None],
                      versions: dict[str, int | None], airflow_run_id: str, inputs: list[str]) -> dict:
        """Chạy hợp đồng; ghi báo cáo + state. Vi phạm -> quarantine + ContractViolation (422)."""
        spec = load_contract(Path(self.settings.contracts_dir) / spec_file)
        con = duckdb.connect()
        for name, table in views.items():
            if table is None:
                raise PreconditionFailed(f"chưa có dữ liệu cho {name}; chạy bước silver trước")
            con.register(name, table)
        with self.lineage.run(step, airflow_run_id, inputs) as ctx:
            results = run_contract(con, spec)
            failed = [r for r in results if r.violations > 0]
            now = utcnow()
            stamp = f"{now:%Y%m%d}/{now:%H%M%S}-{step}-{ctx['run_id'][:8]}"
            report = {
                "contract": spec.get("id"), "version": spec.get("version"), "step": step,
                "airflow_run_id": airflow_run_id, "checked_at": now.isoformat(),
                "ok": not failed, "checks": [r.as_dict() for r in results], "input_versions": versions,
            }
            self.lake.put_json(f"contracts/{stamp}.json", report)
            self.lake.put_json(f"contracts/latest-{step}.json", report)
            state = {"ok": not failed, "versions": versions, "run_id": ctx["run_id"],
                     "checked_at": now.isoformat(), "failed": [r.id for r in failed]}
            self.lake.put_json(state_key, state)
            if failed:
                self.lake.put_json(f"quarantine/contract/{stamp}.json", {
                    "step": step, "airflow_run_id": airflow_run_id, "quarantined_at": now.isoformat(),
                    "violations": [{**r.as_dict(), "rows": r.sample} for r in failed],
                })
                for r in failed:
                    metrics.CONTRACT_FAILURES.labels(r.dataset).inc()
                    metrics.QUARANTINED.labels("contract").inc(r.violations)
                raise ContractViolation(
                    f"{len(failed)} kiểm tra hợp đồng dữ liệu vi phạm; Gold/Qdrant giữ nguyên phiên bản đã công bố",
                    [r.as_dict() for r in failed])
            ctx["outputs"] = {}
        return {"ok": True, "checks": len(results), "changed": True}
