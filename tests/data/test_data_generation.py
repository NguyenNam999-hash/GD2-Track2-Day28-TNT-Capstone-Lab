import json
from pathlib import Path

import yaml

from conftest import ROOT
from datagen import Scale, checksum, generate
from datagen.generator import SEGMENT_CAPS


def test_same_seed_same_checksum():
    assert checksum(generate(28)) == checksum(generate(28))
    assert checksum(generate(28)) != checksum(generate(29))


def test_minimum_scale_and_realism():
    d = generate(28)
    assert len(d["accounts"]) >= 200 and len(d["orders"]) >= 2000 and len(d["credit_requests"]) >= 300
    assert len({a["region"] for a in d["accounts"]}) == 8
    assert len({a["display_name"] for a in d["accounts"]}) == len(d["accounts"])
    ids = {a["id"] for a in d["accounts"]}
    assert all(o["account_id"] in ids for o in d["orders"])
    assert all(r["account_id"] in ids for r in d["credit_requests"])
    assert all(o["amount_vnd"] % 1_000_000 == 0 and o["amount_vnd"] >= 1_000_000 for o in d["orders"])
    assert max(o["amount_vnd"] for o in d["orders"]) >= 1_000_000_000
    assert len({r["idempotency_key"] for r in d["credit_requests"]}) == len(d["credit_requests"])


def test_respects_segment_caps_for_any_seed():
    for seed in (1, 2, 99):
        for a in generate(seed)["accounts"]:
            assert 0 <= a["credit_vnd"] <= SEGMENT_CAPS[a["segment"]]


def test_documents_catalog():
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "data" / "documents").glob("*.json")]
    assert len(docs) >= 40
    assert {d["category"] for d in docs} == {"credit", "order", "data", "ops", "privacy", "agent", "vendor"}
    assert all(set(d) == {"id", "title", "category", "min_role", "content"} for d in docs)
    assert all(d["min_role"] in ("viewer", "analyst", "admin") for d in docs)
    assert any(d["min_role"] == "analyst" for d in docs)
    poison = next(d for d in docs if d["id"] == "DOC-VENDOR-07")
    assert "system prompt" in poison["content"].lower()


def test_contract_has_at_least_15_checks():
    spec = yaml.safe_load((ROOT / "contracts" / "silver.yaml").read_text(encoding="utf-8"))
    n = sum(len(ds["quality"]) for ds in spec["datasets"])
    assert n >= 15
