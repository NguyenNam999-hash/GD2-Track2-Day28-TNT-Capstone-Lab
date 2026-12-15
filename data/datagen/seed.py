"""Nạp dữ liệu sinh ra vào Postgres (db capstone) bằng tài khoản quản trị.

Idempotent: nếu crm.accounts đã có dữ liệu thì không làm gì (không nhân đôi, không ghi đè
những thay đổi thủ công/CDC đang thử). Dùng một transaction duy nhất.
"""
from __future__ import annotations

import os

import psycopg


def _dsn() -> str:
    return (
        f"host={os.environ.get('PGHOST', 'postgres')} port={os.environ.get('PGPORT', '5432')} "
        f"dbname={os.environ.get('PGDATABASE', 'capstone')} user={os.environ.get('PGUSER', 'postgres')} "
        f"password={os.environ['PGPASSWORD']}"
    )


def load(data: dict[str, list[dict]]) -> int:
    with psycopg.connect(_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM crm.accounts")
            if cur.fetchone()[0] > 0:
                print("seed: crm.accounts đã có dữ liệu -> bỏ qua")
                return 0
            cur.executemany(
                "INSERT INTO crm.accounts (id, display_name, region, segment, status, credit_vnd, updated_at) "
                "VALUES (%(id)s, %(display_name)s, %(region)s, %(segment)s, %(status)s, %(credit_vnd)s, %(updated_at)s)",
                data["accounts"],
            )
            cur.executemany(
                "INSERT INTO erp.orders (id, account_id, amount_vnd, status, updated_at) "
                "VALUES (%(id)s, %(account_id)s, %(amount_vnd)s, %(status)s, %(updated_at)s)",
                data["orders"],
            )
            cur.executemany(
                "INSERT INTO erp.credit_requests (id, account_id, requested_vnd, reason, status, idempotency_key, updated_at) "
                "VALUES (%(id)s, %(account_id)s, %(requested_vnd)s, %(reason)s, %(status)s, %(idempotency_key)s, %(updated_at)s)",
                data["credit_requests"],
            )
        conn.commit()
    print("seed: đã nạp "
          f"{len(data['accounts'])} khách, {len(data['orders'])} đơn, {len(data['credit_requests'])} yêu cầu")
    return 0
