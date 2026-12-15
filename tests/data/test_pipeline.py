"""Kiểm thử các bất biến của pipeline CDC (pseudocode/01-pipeline.md) với Kafka/Postgres giả lập."""
import json

import pytest

from app import cdc
from app.errors import ContractViolation, PreconditionFailed
from conftest import T_ACC, T_ORD, T_REQ, envelope, run_cdc, snapshot


def truth(data):
    """Sự thật tính độc lập từ dữ liệu nguồn (định nghĩa: confirmed + paid)."""
    out = {}
    for a in data["accounts"]:
        mine = [o for o in data["orders"] if o["account_id"] == a["id"] and o["status"] in ("confirmed", "paid")]
        out[a["id"]] = (a["credit_vnd"], len(mine), sum(o["amount_vnd"] for o in mine),
                        sum(1 for r in data["credit_requests"]
                            if r["account_id"] == a["id"] and r["status"] == "submitted"))
    return out


def gold_map(p):
    v = p.lake.get_json("manifests/latest.json")["gold_version"]
    rows = p.lake.read("gold/account_facts", version=v).to_pylist()
    return {r["account_id"]: (r["credit_vnd"], r["confirmed_orders"], r["confirmed_total_vnd"], r["open_requests"])
            for r in rows}


def test_end_to_end_matches_independent_truth(env, small):
    snapshot(env.kafka, small)
    out = run_cdc(env.p)
    assert out["publish"]["accounts"] == len(small["accounts"])
    assert gold_map(env.p) == truth(small)
    # serving.account_features giữ cùng giá trị và cùng gold_version với Gold
    assert {k: (v["credit_vnd"], v["confirmed_orders"], v["confirmed_total_vnd"], v["open_requests"])
            for k, v in env.pg.rows.items()} == truth(small)
    assert {v["gold_version"] for v in env.pg.rows.values()} == {out["publish"]["gold_version"]}
    m = env.p.lake.get_json("manifests/latest.json")
    assert m["gold_version"] == out["gold"]["gold_version"] and "published_at" in m and "cdc_delay_seconds" in m


def test_replay_is_idempotent(env, small):
    snapshot(env.kafka, small)
    run_cdc(env.p)
    rows = env.p.lake.read("bronze/cdc").num_rows
    versions = {t: env.p.lake.version(t) for t in ("bronze/cdc", "silver/accounts", "gold/account_facts")}
    second = run_cdc(env.p)
    assert second["bronze"]["changed"] is False and "silver" not in second  # DAG dừng sớm
    assert env.p.lake.read("bronze/cdc").num_rows == rows
    # chạy tay lại silver/gold: nội dung không đổi -> không tạo version mới
    assert cdc.silver(env.p, "x")["changed"] is False
    assert cdc.gold(env.p, "x")["changed"] is False
    assert {t: env.p.lake.version(t) for t in versions} == versions


def test_replay_of_same_kafka_messages_does_not_duplicate_bronze(env, small):
    snapshot(env.kafka, small)
    cdc.bronze(env.p, "a")
    n = env.p.lake.read("bronze/cdc").num_rows
    cdc.bronze(env.p, "b")
    assert env.p.lake.read("bronze/cdc").num_rows == n == (
        len(small["accounts"]) + len(small["orders"]) + len(small["credit_requests"]))


def test_update_event_bumps_gold_and_facts(env, small):
    snapshot(env.kafka, small)
    first = run_cdc(env.p)["publish"]["gold_version"]
    acc = dict(small["accounts"][0], credit_vnd=small["accounts"][0]["credit_vnd"] // 2 // 1_000_000 * 1_000_000 + 1_000_000)
    env.kafka.produce(T_ACC, {"id": acc["id"]}, envelope("u", acc, before=small["accounts"][0], ts=2_000_000))
    second = run_cdc(env.p)
    assert second["publish"]["gold_version"] > first
    assert gold_map(env.p)[acc["id"]][0] == acc["credit_vnd"]
    assert env.pg.rows[acc["id"]]["credit_vnd"] == acc["credit_vnd"]


def test_cap_violation_blocks_gold_then_fix_republishes(env, small):
    snapshot(env.kafka, small)
    ok = run_cdc(env.p)["publish"]["gold_version"]
    victim = small["accounts"][1]
    bad = dict(victim, credit_vnd=50_000_000_000)  # vượt mọi trần
    env.kafka.produce(T_ACC, {"id": victim["id"]}, envelope("u", bad, before=victim, ts=2_000_000))
    cdc.bronze(env.p, "r1")
    cdc.silver(env.p, "r1")
    with pytest.raises(ContractViolation) as e:
        cdc.contract(env.p, "r1")
    assert [f["id"] for f in e.value.failed] == ["accounts_credit_within_segment_cap"]
    # Gold và manifest giữ nguyên; gold/publish bị chặn nếu ai đó gọi thẳng
    assert env.p.lake.get_json("manifests/latest.json")["gold_version"] == ok
    with pytest.raises(PreconditionFailed):
        cdc.gold(env.p, "r1")
    with pytest.raises(PreconditionFailed):
        cdc.publish(env.p, "r1")
    assert env.pg.rows[victim["id"]]["credit_vnd"] == victim["credit_vnd"]
    # có quarantine + báo cáo
    q = env.p.lake.list_keys("quarantine/contract/")
    assert len(q) == 1 and victim["id"] in json.dumps(env.p.lake.get_json(q[0]))
    # chưa sửa nguồn: bronze vẫn báo còn việc dở (pending) nên DAG tiếp tục đỏ, không bị "xanh giả"
    assert cdc.bronze(env.p, "r2")["changed"] is True
    # sửa nguồn -> xanh, Gold công bố lại
    env.kafka.produce(T_ACC, {"id": victim["id"]}, envelope("u", victim, before=bad, ts=3_000_000))
    fixed = run_cdc(env.p, "r3")
    assert fixed["publish"]["gold_version"] == ok  # nội dung Gold trở lại y như cũ -> cùng version
    assert env.p.lake.get_json("manifests/latest.json")["source_bronze_version"] == env.p.lake.version("bronze/cdc")
    assert cdc.bronze(env.p, "r4")["changed"] is False


def test_delete_removes_account_from_silver_gold_serving(env, small):
    snapshot(env.kafka, small)
    run_cdc(env.p)
    gone = small["accounts"][2]["id"]
    # xóa khách -> cascade xóa đơn/yêu cầu của khách (đúng như Postgres ON DELETE CASCADE)
    for o in [o for o in small["orders"] if o["account_id"] == gone]:
        env.kafka.produce(T_ORD, {"id": o["id"]}, envelope("d", None, before=o, ts=2_000_000))
        env.kafka.produce(T_ORD, {"id": o["id"]}, None)
    for r in [r for r in small["credit_requests"] if r["account_id"] == gone]:
        env.kafka.produce(T_REQ, {"id": r["id"]}, envelope("d", None, before=r, ts=2_000_000))
        env.kafka.produce(T_REQ, {"id": r["id"]}, None)
    env.kafka.produce(T_ACC, {"id": gone}, envelope("d", None, before=small["accounts"][2], ts=2_000_000))
    env.kafka.produce(T_ACC, {"id": gone}, None)  # tombstone
    run_cdc(env.p)
    assert gone not in gold_map(env.p) and gone not in env.pg.rows
    assert gone not in {r["id"] for r in env.p.lake.read("silver/accounts").to_pylist()}
    assert len(gold_map(env.p)) == len(small["accounts"]) - 1


def test_delete_then_recreate_same_key(env, small):
    snapshot(env.kafka, small)
    run_cdc(env.p)
    a = small["accounts"][3]
    env.kafka.produce(T_ACC, {"id": a["id"]}, None)
    env.kafka.produce(T_ACC, {"id": a["id"]}, envelope("c", dict(a, credit_vnd=a["credit_vnd"]), ts=3_000_000))
    # orders của khách vẫn còn nên FK vẫn hợp lệ
    run_cdc(env.p)
    assert a["id"] in gold_map(env.p)


def test_bad_envelope_goes_to_quarantine_not_bronze_and_is_not_reread(env, small):
    snapshot(env.kafka, small)
    env.kafka.produce(T_ACC, {"id": "C-9999"}, {"op": "zzz", "after": {"id": "C-9999"}})
    env.kafka.produce(T_ACC, {"id": "X-1"}, envelope("c", {"id": "X-1"}))
    env.kafka.produce(T_ACC, {"id": "C-1"}, b"not json{")
    env.kafka.produce(T_ORD, {"id": "O-5"}, envelope("c", {"id": "O-6"}))  # id lệch khóa
    b = cdc.bronze(env.p, "a")
    assert b["quarantined"] == 4
    bronze_ids = {r["key_id"] for r in env.p.lake.read("bronze/cdc").to_pylist()}
    assert not bronze_ids & {"C-9999", "X-1", "C-1", "O-5"}
    assert env.p.lake.read("quarantine/cdc").num_rows == 4
    again = cdc.bronze(env.p, "b")  # không đọc lại / không nhân đôi quarantine
    assert again["quarantined"] == 0 and env.p.lake.read("quarantine/cdc").num_rows == 4


def test_orphan_foreign_key_and_bad_type_are_caught_by_contract(env, small):
    snapshot(env.kafka, small)
    env.kafka.produce(T_ORD, {"id": "O-999999"}, envelope(
        "c", {"id": "O-999999", "account_id": "C-404404", "amount_vnd": "abc", "status": "weird",
              "updated_at": "x"}))
    cdc.bronze(env.p, "a")
    cdc.silver(env.p, "a")
    with pytest.raises(ContractViolation) as e:
        cdc.contract(env.p, "a")
    failed = {f["id"] for f in e.value.failed}
    assert {"orders_account_fk", "orders_amount_non_negative", "orders_status_domain"} <= failed


def test_publish_failure_is_retried_without_losing_work(env, small):
    snapshot(env.kafka, small)
    cdc.bronze(env.p, "a"); cdc.silver(env.p, "a"); cdc.contract(env.p, "a"); cdc.gold(env.p, "a")
    env.pg.fail_next = True
    with pytest.raises(RuntimeError):
        cdc.publish(env.p, "a")
    assert env.pg.rows == {} and env.p.lake.get_json("manifests/latest.json") is None  # transaction rollback
    nxt = cdc.bronze(env.p, "b")
    assert nxt["changed"] is True and nxt["rows"] == 0  # còn việc dở -> DAG chạy tiếp
    run = cdc.silver(env.p, "b"), cdc.contract(env.p, "b"), cdc.gold(env.p, "b"), cdc.publish(env.p, "b")
    assert len(env.pg.rows) == len(small["accounts"])
    assert run[2]["changed"] is False  # Gold không bị ghi lại


def test_lineage_events_have_row_counts(env, small):
    snapshot(env.kafka, small)
    run_cdc(env.p)
    events = env.p.lineage.recent(100)
    assert {e["eventType"] for e in events} == {"START", "COMPLETE"}
    gold_done = next(e for e in events if e["job"]["name"] == "pipeline.gold" and e["eventType"] == "COMPLETE")
    counts = {o["name"]: o["outputFacets"]["outputStatistics"]["rowCount"] for o in gold_done["outputs"]}
    assert counts["gold/account_facts"] == len(small["accounts"])
    assert [e["eventTime"] for e in events] == sorted((e["eventTime"] for e in events), reverse=True)


def test_failed_step_emits_fail_event(env, small):
    snapshot(env.kafka, small)
    env.kafka.produce(T_ACC, {"id": "C-1001"}, envelope("u", dict(small["accounts"][0], credit_vnd=10 ** 13)))
    cdc.bronze(env.p, "a"); cdc.silver(env.p, "a")
    with pytest.raises(ContractViolation):
        cdc.contract(env.p, "a")
    assert any(e["eventType"] == "FAIL" and e["job"]["name"] == "pipeline.contract"
               for e in env.p.lineage.recent(50))


def test_kafka_reset_against_existing_lake_is_detected(env, small):
    from app.errors import UpstreamError
    snapshot(env.kafka, small)
    cdc.bronze(env.p, "a")
    env.kafka.topics.clear()
    snapshot(env.kafka, {"accounts": small["accounts"][:2], "orders": [], "credit_requests": []})
    with pytest.raises(UpstreamError):
        cdc.bronze(env.p, "b")
