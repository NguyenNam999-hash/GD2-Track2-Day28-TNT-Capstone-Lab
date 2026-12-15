"""Sự kiện OpenLineage (RunEvent) ghi vào lake: lineage/YYYYMMDD/<ts>-<job>-<type>-<run>.json"""
from __future__ import annotations

import itertools
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from .lake import Lake

PRODUCER = "https://github.com/vin-day28/pipeline"
SCHEMA_URL = "https://openlineage.io/spec/1-0-5/OpenLineage.json#/definitions/RunEvent"
NAMESPACE = "vin-day28"

_seq = itertools.count()
_seq_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Lineage:
    def __init__(self, lake: Lake):
        self.lake = lake

    def emit(self, step: str, run_id: str, event_type: str, airflow_run_id: str,
             inputs: list[str] | None = None, outputs: dict[str, int] | None = None,
             error: str | None = None) -> dict:
        now = _now()
        event = {
            "eventType": event_type,
            "eventTime": now.isoformat(),
            "producer": PRODUCER,
            "schemaURL": SCHEMA_URL,
            "run": {"runId": run_id, "facets": {"airflow": {"run_id": airflow_run_id}}},
            "job": {"namespace": NAMESPACE, "name": f"pipeline.{step}"},
            "inputs": [{"namespace": "lake", "name": n} for n in (inputs or [])],
            "outputs": [{
                "namespace": "lake", "name": name,
                "outputFacets": {"outputStatistics": {"rowCount": rows}},
            } for name, rows in (outputs or {}).items()],
        }
        if error:
            event["run"]["facets"]["errorMessage"] = {"message": error[:2000], "programmingLanguage": "python"}
        with _seq_lock:
            n = next(_seq)
        key = (f"lineage/{now:%Y%m%d}/{now:%H%M%S%f}-{n:06d}-{step}-{event_type}-{run_id[:8]}.json")
        self.lake.put_json(key, event)
        return event

    @contextmanager
    def run(self, step: str, airflow_run_id: str, inputs: list[str] | None = None):
        """START ... COMPLETE/FAIL. Khối with nhận `ctx` để điền outputs; lỗi -> FAIL rồi ném lại."""
        run_id = str(uuid.uuid4())
        ctx = {"run_id": run_id, "outputs": {}}
        self.emit(step, run_id, "START", airflow_run_id, inputs)
        try:
            yield ctx
        except Exception as exc:
            self.emit(step, run_id, "FAIL", airflow_run_id, inputs, ctx["outputs"], error=str(exc))
            raise
        self.emit(step, run_id, "COMPLETE", airflow_run_id, inputs, ctx["outputs"])

    def recent(self, limit: int) -> list[dict]:
        """`limit` sự kiện mới nhất (mới -> cũ), duyệt theo ngày từ gần nhất."""
        limit = max(1, min(limit, 500))
        days = sorted({k.split("/")[1] for k in self.lake.list_keys("lineage/")}, reverse=True)
        events: list[dict] = []
        for day in days:
            keys = self.lake.list_keys(f"lineage/{day}/")
            for key in reversed(keys):
                ev = self.lake.get_json(key)
                if ev:
                    events.append(ev)
                if len(events) >= limit:
                    return events
        return events
