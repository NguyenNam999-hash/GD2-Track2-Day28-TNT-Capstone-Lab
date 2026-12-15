"""Gọi API pipeline từ task Airflow.

- HTTP 422 (vi phạm hợp đồng dữ liệu) hoặc 409 (điều kiện tiên quyết sai) -> AirflowFailException: task FAIL,
  KHÔNG retry; các task phía sau thành upstream_failed nên Gold không được công bố.
- Lỗi tạm thời (5xx, mạng) -> exception thường, Airflow retry theo `retries`.
"""
import os

import requests
from airflow.exceptions import AirflowFailException

PIPELINE_URL = os.environ.get("PIPELINE_URL", "http://pipeline:8000")
TOKEN = os.environ["PIPELINE_TOKEN"]
TIMEOUT = int(os.environ.get("PIPELINE_STEP_TIMEOUT", "600"))


def call_step(step: str, run_id: str) -> dict:
    resp = requests.post(
        f"{PIPELINE_URL}/steps/{step}",
        json={"airflow_run_id": run_id},
        headers={"Authorization": f"Bearer {TOKEN}"},
        timeout=TIMEOUT,
    )
    if resp.status_code in (409, 422):
        raise AirflowFailException(f"{step}: HTTP {resp.status_code} (không retry): {resp.text[:2000]}")
    resp.raise_for_status()
    return resp.json()


def step_callable(step: str):
    def _run(run_id=None, **_):
        return call_step(step, run_id or "manual")
    return _run


def changed_callable(step: str):
    """Dùng cho ShortCircuitOperator: changed=false -> bỏ qua toàn bộ task phía sau (DAG xanh, dừng sớm)."""
    def _run(run_id=None, **_):
        return bool(call_step(step, run_id or "manual").get("changed"))
    return _run
