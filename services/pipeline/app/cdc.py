"""Các bước CDC: bronze -> silver -> contract -> gold -> publish."""
from __future__ import annotations

import json
import re
from datetime import timedelta

import duckdb
import pyarrow as pa

from . import metrics
from .core import Pipeline, to_arrow, utcnow
from .definitions import (CONFIRMED_ORDER_STATUSES, OPEN_REQUEST_STATUSES, TOPICS, VALID_OPS, sql_in)
from .errors import PreconditionFailed, UpstreamError

BRONZE = "bronze/cdc"
QUARANTINE_CDC = "quarantine/cdc"
SILVER_TABLES = ("accounts", "orders", "credit_requests")
MANIFEST_KEY = "manifests/latest.json"
CONTRACT_STATE = "state/contract_silver.json"
SILVER_SOURCE_STATE = "state/silver_source.json"
BRONZE_LAST_STATE = "state/bronze_last.json"

BRONZE_SCHEMA = pa.schema([
    ("topic", pa.string()), ("partition", pa.int32()), ("offset_id", pa.int64()), ("key_id", pa.string()),
    ("op", pa.string()), ("after_json", pa.string()), ("source_ms", pa.int64()), ("ingested_ms", pa.int64()),
])
QUARANTINE_SCHEMA = pa.schema([
    ("topic", pa.string()), ("partition", pa.int32()), ("offset_id", pa.int64()),
    ("reason", pa.string()), ("raw", pa.string()), ("ingested_ms", pa.int64()),
])


def _table(rows: list[dict], schema: pa.Schema) -> pa.Table:
    return pa.Table.from_pylist(rows, schema=schema)


# --------------------------------------------------------------------------- bronze
def _high_water(p: Pipeline) -> dict[tuple[str, int], int]:
    """Offset lớn nhất đã xử lý (Bronze hợp lệ + cách ly) theo (topic, partition)."""
    out: dict[tuple[str, int], int] = {}
    for table in (BRONZE, QUARANTINE_CDC):
        data = p.lake.read(table)
        if data is None or data.num_rows == 0:
            continue
        con = duckdb.connect()
        con.register("t", data)
        for topic, part, off in con.execute(
                "SELECT topic, partition, max(offset_id) FROM t GROUP BY 1, 2").fetchall():
            key = (topic, int(part))
            out[key] = max(out.get(key, -1), int(off))
    return out


def _parse(msg, now_ms: int) -> tuple[dict | None, dict | None]:
    """Trả (dòng bronze, dòng quarantine); đúng một trong hai khác None."""
    def bad(reason: str):
        raw = (msg.value or b"")[:4000].decode("utf-8", "replace")
        return None, {"topic": msg.topic, "partition": msg.partition, "offset_id": msg.offset,
                      "reason": reason, "raw": raw, "ingested_ms": now_ms}

    prefix = TOPICS[msg.topic][1]
    key_re = re.compile(rf"^{prefix}-[0-9]+$")
    try:
        key = json.loads(msg.key) if msg.key else None
    except ValueError:
        return bad("khóa bản ghi không phải JSON")
    key_id = key.get("id") if isinstance(key, dict) else None
    if not isinstance(key_id, str) or not key_re.match(key_id):
        return bad(f"khóa không đúng dạng {prefix}-<số>")

    if msg.value is None:  # tombstone sau delete
        return {"topic": msg.topic, "partition": msg.partition, "offset_id": msg.offset, "key_id": key_id,
                "op": "t", "after_json": None, "source_ms": msg.timestamp_ms, "ingested_ms": now_ms}, None
    try:
        env = json.loads(msg.value)
    except ValueError:
        return bad("giá trị không phải JSON")
    if isinstance(env, dict) and "op" not in env and isinstance(env.get("payload"), dict):
        env = env["payload"]  # converter bật schemas.enable
    if not isinstance(env, dict) or env.get("op") not in VALID_OPS:
        return bad("envelope thiếu hoặc sai trường op")
    op = env["op"]
    after = env.get("after")
    if op != "d":
        if not isinstance(after, dict):
            return bad("thiếu trường after")
        if after.get("id") != key_id:
            return bad("id trong after không khớp khóa bản ghi")
    source = env.get("source") or {}
    source_ms = source.get("ts_ms") or env.get("ts_ms") or msg.timestamp_ms
    return {"topic": msg.topic, "partition": msg.partition, "offset_id": msg.offset, "key_id": key_id,
            "op": op, "after_json": json.dumps(after, ensure_ascii=False, sort_keys=True) if after else None,
            "source_ms": int(source_ms), "ingested_ms": now_ms}, None


def _pending(p: Pipeline, bronze_version: int | None) -> bool:
    """Còn việc dở: Bronze đã có dữ liệu mà Gold công bố chưa dựa trên đúng phiên bản Bronze đó."""
    if bronze_version is None:
        return False
    manifest = p.lake.get_json(MANIFEST_KEY)
    return manifest is None or manifest.get("source_bronze_version") != bronze_version


def bronze(p: Pipeline, airflow_run_id: str) -> dict:
    topics = list(TOPICS)
    with p.lineage.run("bronze", airflow_run_id, [f"kafka:{t}" for t in topics]) as ctx:
        source = p.source()
        ends = source.end_offsets(topics)
        done = _high_water(p)
        starts = {tp: done.get(tp, -1) + 1 for tp in ends}
        for tp, start in starts.items():
            if start > ends[tp]:
                raise UpstreamError(
                    f"{tp[0]}[{tp[1]}]: Bronze đã tới offset {start - 1} nhưng Kafka chỉ có {ends[tp]} bản ghi "
                    "(Kafka bị đặt lại mà lake thì không?). Xóa lake hoặc nạp lại Kafka trước khi chạy tiếp.")
        metrics.CDC_LAG.set(sum(max(0, ends[tp] - starts[tp]) for tp in ends))
        msgs = source.read(starts, p.settings.bronze_max_records) if any(
            ends[tp] > starts[tp] for tp in ends) else []

        now_ms = int(utcnow().timestamp() * 1000)
        good: list[dict] = []
        quarantined: list[dict] = []
        for m in msgs:
            row, q = _parse(m, now_ms)
            (good if row else quarantined).append(row or q)

        if quarantined:
            p.lake.append(QUARANTINE_CDC, _table(quarantined, QUARANTINE_SCHEMA))
            metrics.QUARANTINED.labels("cdc_envelope").inc(len(quarantined))
        if good:
            p.lake.append(BRONZE, _table(good, BRONZE_SCHEMA))
            metrics.BRONZE_ROWS.inc(len(good))
            newest = max(r["source_ms"] for r in good)
            p.lake.put_json(BRONZE_LAST_STATE, {
                "ingested_ms": now_ms, "max_source_ms": newest,
                "delay_seconds": max(0.0, (now_ms - newest) / 1000.0)})
            metrics.CDC_DELAY.set(max(0.0, (now_ms - newest) / 1000.0))
        ctx["outputs"] = {BRONZE: len(good)}

        version = p.lake.version(BRONZE)
        pending = _pending(p, version)
        metrics.BRONZE_HEARTBEAT.set(utcnow().timestamp())
        return {"changed": bool(good) or pending, "rows": len(good), "quarantined": len(quarantined),
                "pending_publish": pending and not good, "bronze_version": version}


# --------------------------------------------------------------------------- silver
_LATEST = """
  SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY key_id ORDER BY offset_id DESC, partition DESC) AS rn
    FROM bronze WHERE topic = ?
  ) WHERE rn = 1 AND op IN ('c', 'u', 'r') AND after_json IS NOT NULL
"""


def _j(field: str) -> str:
    return f"json_extract_string(after_json, '$.{field}')"


SILVER_SQL = {
    "accounts": f"""
        WITH latest AS ({_LATEST})
        SELECT {_j('id')} AS id, {_j('display_name')} AS display_name, {_j('region')} AS region,
               {_j('segment')} AS segment, {_j('status')} AS status,
               TRY_CAST({_j('credit_vnd')} AS BIGINT) AS credit_vnd, {_j('updated_at')} AS updated_at
        FROM latest ORDER BY key_id""",
    "orders": f"""
        WITH latest AS ({_LATEST})
        SELECT {_j('id')} AS id, {_j('account_id')} AS account_id,
               TRY_CAST({_j('amount_vnd')} AS BIGINT) AS amount_vnd, {_j('status')} AS status,
               {_j('updated_at')} AS updated_at
        FROM latest ORDER BY key_id""",
    "credit_requests": f"""
        WITH latest AS ({_LATEST})
        SELECT {_j('id')} AS id, {_j('account_id')} AS account_id,
               TRY_CAST({_j('requested_vnd')} AS BIGINT) AS requested_vnd, {_j('reason')} AS reason,
               {_j('status')} AS status, {_j('idempotency_key')} AS idempotency_key,
               {_j('updated_at')} AS updated_at
        FROM latest ORDER BY key_id""",
}


def silver(p: Pipeline, airflow_run_id: str) -> dict:
    with p.lineage.run("silver", airflow_run_id, [BRONZE]) as ctx:
        data = p.lake.read(BRONZE)
        if data is None:
            return {"changed": False, "reason": "Bronze chưa có dữ liệu"}
        bronze_version = p.lake.version(BRONZE)
        con = duckdb.connect()
        con.register("bronze", data)
        changed_any = False
        report: dict[str, dict] = {}
        for topic, (name, _) in TOPICS.items():
            table = to_arrow(con.execute(SILVER_SQL[name], [topic]))
            changed, version = p.lake.write_if_changed(f"silver/{name}", table, ["id"])
            changed_any |= changed
            ctx["outputs"][f"silver/{name}"] = table.num_rows
            metrics.TABLE_ROWS.labels(f"silver/{name}").set(table.num_rows)
            report[name] = {"rows": table.num_rows, "version": version, "changed": changed}
        p.lake.put_json(SILVER_SOURCE_STATE, {"bronze_version": bronze_version})
        return {"changed": changed_any, "bronze_version": bronze_version, "tables": report}


# --------------------------------------------------------------------------- contract
def _silver_views(p: Pipeline) -> tuple[dict[str, pa.Table | None], dict[str, int | None]]:
    views = {f"silver_{n}": p.lake.read(f"silver/{n}") for n in SILVER_TABLES}
    versions = {n: p.lake.version(f"silver/{n}") for n in SILVER_TABLES}
    return views, versions


def contract(p: Pipeline, airflow_run_id: str) -> dict:
    views, versions = _silver_views(p)
    return p.contract_step(step="contract", spec_file="silver.yaml", state_key=CONTRACT_STATE, views=views,
                           versions=versions, airflow_run_id=airflow_run_id,
                           inputs=[f"silver/{n}" for n in SILVER_TABLES])


def _require_contract_ok(p: Pipeline) -> None:
    state = p.lake.get_json(CONTRACT_STATE)
    current = {n: p.lake.version(f"silver/{n}") for n in SILVER_TABLES}
    if not state or not state.get("ok") or state.get("versions") != current:
        raise PreconditionFailed(
            "hợp đồng dữ liệu chưa đạt cho phiên bản Silver hiện tại; không tạo/công bố Gold")


# --------------------------------------------------------------------------- gold
def _facts_sql() -> str:
    return f"""
        SELECT a.id AS account_id, a.display_name, a.region, a.segment, a.status,
               a.credit_vnd::BIGINT AS credit_vnd,
               COALESCE(o.n, 0)::BIGINT AS confirmed_orders,
               COALESCE(o.total, 0)::BIGINT AS confirmed_total_vnd,
               COALESCE(r.n, 0)::BIGINT AS open_requests
        FROM silver_accounts a
        LEFT JOIN (SELECT account_id, count(*) AS n, sum(amount_vnd) AS total FROM silver_orders
                   WHERE status IN {sql_in(CONFIRMED_ORDER_STATUSES)} GROUP BY account_id) o ON o.account_id = a.id
        LEFT JOIN (SELECT account_id, count(*) AS n FROM silver_credit_requests
                   WHERE status IN {sql_in(OPEN_REQUEST_STATUSES)} GROUP BY account_id) r ON r.account_id = a.id
        ORDER BY a.id"""


REGION_SQL = """
    SELECT region,
           count(*)::BIGINT AS accounts,
           count(*) FILTER (WHERE status = 'active')::BIGINT AS active_accounts,
           COALESCE(sum(credit_vnd), 0)::BIGINT AS total_credit_vnd,
           COALESCE(sum(confirmed_orders), 0)::BIGINT AS confirmed_orders,
           COALESCE(sum(confirmed_total_vnd), 0)::BIGINT AS confirmed_total_vnd,
           COALESCE(sum(open_requests), 0)::BIGINT AS open_requests
    FROM account_facts GROUP BY region ORDER BY region"""


def gold(p: Pipeline, airflow_run_id: str) -> dict:
    _require_contract_ok(p)
    with p.lineage.run("gold", airflow_run_id, [f"silver/{n}" for n in SILVER_TABLES]) as ctx:
        con = duckdb.connect()
        for n in SILVER_TABLES:
            table = p.lake.read(f"silver/{n}")
            con.register(f"silver_{n}", table)
        facts = to_arrow(con.execute(_facts_sql()))
        con.register("account_facts", facts)
        regions = to_arrow(con.execute(REGION_SQL))
        f_changed, f_version = p.lake.write_if_changed("gold/account_facts", facts, ["account_id"])
        r_changed, r_version = p.lake.write_if_changed("gold/region_summary", regions, ["region"])
        ctx["outputs"] = {"gold/account_facts": facts.num_rows, "gold/region_summary": regions.num_rows}
        metrics.TABLE_ROWS.labels("gold/account_facts").set(facts.num_rows)
        metrics.TABLE_ROWS.labels("gold/region_summary").set(regions.num_rows)
        return {"changed": f_changed or r_changed, "gold_version": f_version, "region_summary_version": r_version,
                "accounts": facts.num_rows}


# --------------------------------------------------------------------------- publish
UPSERT_SQL = """
INSERT INTO serving.account_features
  (account_id, display_name, region, segment, status, credit_vnd, confirmed_orders,
   confirmed_total_vnd, open_requests, gold_version, published_at)
VALUES (%(account_id)s, %(display_name)s, %(region)s, %(segment)s, %(status)s, %(credit_vnd)s,
        %(confirmed_orders)s, %(confirmed_total_vnd)s, %(open_requests)s, %(gold_version)s, %(published_at)s)
ON CONFLICT (account_id) DO UPDATE SET
  display_name = EXCLUDED.display_name, region = EXCLUDED.region, segment = EXCLUDED.segment,
  status = EXCLUDED.status, credit_vnd = EXCLUDED.credit_vnd, confirmed_orders = EXCLUDED.confirmed_orders,
  confirmed_total_vnd = EXCLUDED.confirmed_total_vnd, open_requests = EXCLUDED.open_requests,
  gold_version = EXCLUDED.gold_version, published_at = EXCLUDED.published_at
"""


def publish(p: Pipeline, airflow_run_id: str) -> dict:
    _require_contract_ok(p)
    with p.lineage.run("publish", airflow_run_id, ["gold/account_facts"]) as ctx:
        version = p.lake.version("gold/account_facts")
        if version is None:
            raise PreconditionFailed("chưa có Gold để công bố")
        facts = p.lake.read("gold/account_facts", version=version)
        rows = facts.to_pylist()
        now = utcnow()
        for r in rows:
            r["gold_version"] = version
            r["published_at"] = now
        ids = [r["account_id"] for r in rows]

        conn = p.pg()
        try:
            with conn:  # một transaction: commit khi thoát khối, rollback nếu lỗi
                with conn.cursor() as cur:
                    if rows:
                        cur.executemany(UPSERT_SQL, rows)
                    cur.execute("DELETE FROM serving.account_features WHERE NOT (account_id = ANY(%s))", (ids,))
        finally:
            conn.close()

        last = p.lake.get_json(BRONZE_LAST_STATE) or {}
        source = p.lake.get_json(SILVER_SOURCE_STATE) or {}
        manifest = {
            "gold_version": version,
            "region_summary_version": p.lake.version("gold/region_summary"),
            "published_at": now.isoformat(),
            "published_epoch": now.timestamp(),
            "cdc_delay_seconds": last.get("delay_seconds"),
            "accounts": len(rows),
            "source_bronze_version": source.get("bronze_version"),
            "airflow_run_id": airflow_run_id,
        }
        p.lake.put_json(MANIFEST_KEY, manifest)
        metrics.GOLD_VERSION.set(version)
        metrics.PUBLISHED_SECONDS.set(now.timestamp())
        if last.get("delay_seconds") is not None:
            metrics.CDC_DELAY.set(last["delay_seconds"])
        ctx["outputs"] = {"serving.account_features": len(rows)}
        return {"changed": True, "gold_version": version, "accounts": len(rows)}


def restore_gauges(p: Pipeline) -> None:
    """Sau khi khởi động lại, đặt lại gauge từ manifest để metric không rơi về 0."""
    m = p.lake.get_json(MANIFEST_KEY)
    if m:
        metrics.GOLD_VERSION.set(m["gold_version"])
        metrics.PUBLISHED_SECONDS.set(m["published_epoch"])
        if m.get("cdc_delay_seconds") is not None:
            metrics.CDC_DELAY.set(m["cdc_delay_seconds"])
