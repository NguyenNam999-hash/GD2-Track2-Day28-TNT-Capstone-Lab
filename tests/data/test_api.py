import pytest
from fastapi.testclient import TestClient

from app import main
from conftest import envelope, run_cdc, snapshot

H = {"Authorization": "Bearer test-token"}


@pytest.fixture()
def client(env, small):
    main.pipeline = env.p
    snapshot(env.kafka, small)
    c = TestClient(main.app)
    yield c, env, small
    main.pipeline = None


def test_auth_required_except_health(client):
    c, *_ = client
    assert c.get("/health").json() == {"status": "ok"}
    for path in ("/publication", "/facts/C-1001", "/tables", "/lineage/events", "/metrics"):
        assert c.get(path).status_code == 401
        assert c.get(path, headers={"Authorization": "Bearer sai"}).status_code == 401
    assert c.post("/steps/bronze", json={"airflow_run_id": "x"}).status_code == 401


def test_steps_flow_and_truth_endpoints(client):
    c, env, small = client
    assert c.get("/publication", headers=H).status_code == 404
    b = c.post("/steps/bronze", json={"airflow_run_id": "r1"}, headers=H).json()
    assert b["changed"] is True
    for step in ("silver", "contract", "gold", "publish"):
        assert c.post(f"/steps/{step}", json={"airflow_run_id": "r1"}, headers=H).status_code == 200
    again = c.post("/steps/bronze", json={"airflow_run_id": "r2"}, headers=H).json()
    assert again["changed"] is False

    pub = c.get("/publication", headers=H).json()
    acc = small["accounts"][0]["id"]
    f = c.get(f"/facts/{acc}", headers=H).json()
    assert f["gold_version"] == pub["gold_version"] and f["account_id"] == acc
    assert {"credit_vnd", "confirmed_orders", "confirmed_total_vnd", "open_requests", "region"} <= set(f)
    assert c.get("/facts/C-000000", headers=H).status_code == 404
    assert c.get("/gold/region_summary", headers=H).json()["gold_version"] == pub["gold_version"]
    assert c.get("/facts?limit=3&segment=sme", headers=H).json()["count"] >= 1
    tables = c.get("/tables", headers=H).json()
    assert tables["gold/account_facts"]["rows"] == len(small["accounts"]) and tables["silver/documents"] is None
    ev = c.get("/lineage/events?limit=5", headers=H).json()
    assert ev["count"] == 5
    text = c.get("/metrics", headers=H).text
    for name in ("day28_pipeline_steps_total", "day28_pipeline_gold_version", "day28_pipeline_published_seconds",
                 "day28_pipeline_cdc_delay_seconds"):
        assert name in text


def test_contract_violation_returns_422_and_unknown_step_404(client):
    c, env, small = client
    from conftest import T_ACC
    env.kafka.produce(T_ACC, {"id": small["accounts"][0]["id"]},
                      envelope("u", dict(small["accounts"][0], credit_vnd=10 ** 13)))
    c.post("/steps/bronze", json={"airflow_run_id": "r"}, headers=H)
    c.post("/steps/silver", json={"airflow_run_id": "r"}, headers=H)
    r = c.post("/steps/contract", json={"airflow_run_id": "r"}, headers=H)
    assert r.status_code == 422 and r.json()["failed"][0]["id"] == "accounts_credit_within_segment_cap"
    assert c.post("/steps/gold", json={"airflow_run_id": "r"}, headers=H).status_code == 409
    assert c.post("/steps/nope", json={}, headers=H).status_code == 404
    assert 'outcome="contract_violation"' in c.get("/metrics", headers=H).text
