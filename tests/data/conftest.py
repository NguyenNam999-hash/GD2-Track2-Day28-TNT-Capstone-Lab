"""Fixture dùng chung: Kafka/Postgres/Qdrant/embedding giả lập, lake là thư mục tạm.

Chạy:  PYTHONPATH=services/pipeline:data pytest tests/data -q
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "services" / "pipeline"), str(ROOT / "data")]

from app.config import Settings  # noqa: E402
from app.core import Pipeline  # noqa: E402
from app.kafka_source import Msg  # noqa: E402
from app.lake import Lake  # noqa: E402
from datagen import Scale, generate  # noqa: E402

T_ACC, T_ORD, T_REQ = "vin.crm.accounts", "vin.erp.orders", "vin.erp.credit_requests"


class FakeKafka:
    """Một partition mỗi topic; offset tăng dần, giống Kafka thật."""

    def __init__(self):
        self.topics: dict[str, list[Msg]] = {}

    def produce(self, topic: str, key: dict | None, value: dict | None | bytes, ts: int = 1_000_000):
        log = self.topics.setdefault(topic, [])
        kb = json.dumps(key).encode() if key is not None else None
        vb = value if isinstance(value, (bytes, type(None))) else json.dumps(value).encode()
        log.append(Msg(topic, 0, len(log), kb, vb, ts))

    def source(self):
        outer = self

        class _S:
            def end_offsets(self, topics):
                return {(t, 0): len(outer.topics[t]) for t in topics if t in outer.topics}

            def read(self, starts, max_records):
                out = []
                for (t, p), start in starts.items():
                    out += outer.topics[t][start:]
                return out[:max_records]
        return _S()


def envelope(op: str, after: dict | None, before: dict | None = None, ts: int = 1_000_000) -> dict:
    return {"before": before, "after": after, "op": op, "ts_ms": ts + 5, "source": {"ts_ms": ts}}


class FakePg:
    """Chỉ mô phỏng hai câu lệnh mà publish dùng; giữ bảng serving trong bộ nhớ."""

    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.commits = 0
        self.fail_next = False

    def connect(self):
        return _Conn(self)


class _Conn:
    def __init__(self, pg: FakePg):
        self.pg, self.staged, self.delete_keep = pg, {}, None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        if exc_type is None:
            self.pg.rows.update(self.staged)
            if self.delete_keep is not None:
                self.pg.rows = {k: v for k, v in self.pg.rows.items() if k in self.delete_keep}
            self.pg.commits += 1
        return False

    def cursor(self):
        return _Cur(self)

    def close(self):
        pass


class _Cur:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def executemany(self, sql, rows):
        assert "INSERT INTO serving.account_features" in sql
        if self.conn.pg.fail_next:
            self.conn.pg.fail_next = False
            raise RuntimeError("Postgres giả lập lỗi")
        for r in rows:
            self.conn.staged[r["account_id"]] = dict(r)

    def execute(self, sql, params):
        assert "DELETE FROM serving.account_features" in sql
        self.conn.delete_keep = set(params[0])


class FakeQdrant:
    def __init__(self):
        self.points: dict[int, dict] = {}
        self.dim = None

    def ensure_collection(self, dim):
        self.dim = dim

    def existing(self):
        return {pid: p["payload"].get("revision", "") for pid, p in self.points.items()}

    def upsert(self, points):
        for pt in points:
            assert len(pt["vector"]) == self.dim
            self.points[pt["id"]] = pt

    def delete(self, ids):
        for i in ids:
            self.points.pop(i, None)

    def count(self):
        return len(self.points)


def fake_embedder(texts):
    """Vector 384 chiều xác định theo nội dung (không cần mô hình thật)."""
    import hashlib
    out = []
    for t in texts:
        h = hashlib.sha256(t.encode()).digest()
        out.append([(h[i % 32] - 128) / 128.0 for i in range(384)])
    return out


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELINE_TOKEN", "test-token")
    monkeypatch.setenv("LAKE_URI", str(tmp_path / "lake"))
    monkeypatch.setenv("CONTRACTS_DIR", str(ROOT / "contracts"))
    docs_dir = tmp_path / "documents"
    docs_dir.mkdir()
    for f in (ROOT / "data" / "documents").glob("*.json"):
        (docs_dir / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("DOCS_DIR", str(docs_dir))
    kafka, pg, qdrant = FakeKafka(), FakePg(), FakeQdrant()
    pipe = Pipeline(Settings(), lake=Lake(Settings()), source_factory=kafka.source,
                    pg_connect=pg.connect, embedder=fake_embedder, qdrant=qdrant)
    return type("Env", (), {"p": pipe, "kafka": kafka, "pg": pg, "qdrant": qdrant, "docs_dir": docs_dir,
                            "tmp": tmp_path})


def snapshot(kafka: FakeKafka, data: dict, op: str = "r"):
    for a in data["accounts"]:
        kafka.produce(T_ACC, {"id": a["id"]}, envelope(op, a))
    for o in data["orders"]:
        kafka.produce(T_ORD, {"id": o["id"]}, envelope(op, o))
    for r in data["credit_requests"]:
        kafka.produce(T_REQ, {"id": r["id"]}, envelope(op, r))


@pytest.fixture()
def small():
    return generate(5, Scale(accounts=30, orders=200, requests=40))


def run_cdc(p, run="t"):
    """Chạy cả chuỗi DAG như Airflow: dừng nếu bronze changed=false."""
    from app import cdc
    b = cdc.bronze(p, run)
    if not b["changed"]:
        return {"bronze": b}
    out = {"bronze": b, "silver": cdc.silver(p, run)}
    out["contract"] = cdc.contract(p, run)
    out["gold"] = cdc.gold(p, run)
    out["publish"] = cdc.publish(p, run)
    return out
