"""Các bước tài liệu: docs_bronze -> docs_silver -> docs_contract -> docs_embed (Qdrant)."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import duckdb
import httpx
import pyarrow as pa

from . import metrics
from .core import Pipeline, to_arrow, utcnow
from .errors import PreconditionFailed, UpstreamError

DOCS_BRONZE = "bronze/documents"
DOCS_SILVER = "silver/documents"
DOCS_CONTRACT_STATE = "state/contract_documents.json"
DOCS_EMBED_STATE = "state/docs_embed.json"

BRONZE_SCHEMA = pa.schema([
    ("seq", pa.int64()), ("doc_id", pa.string()), ("revision", pa.string()), ("op", pa.string()),
    ("payload_json", pa.string()), ("ingested_ms", pa.int64()),
])
SILVER_SCHEMA = pa.schema([
    ("doc_id", pa.string()), ("title", pa.string()), ("category", pa.string()), ("min_role", pa.string()),
    ("content", pa.string()), ("revision", pa.string()),
])


# --------------------------------------------------------------------------- bronze
def _latest_bronze(p: Pipeline) -> tuple[pa.Table | None, dict[str, dict]]:
    data = p.lake.read(DOCS_BRONZE)
    latest: dict[str, dict] = {}
    if data is not None:
        for row in sorted(data.to_pylist(), key=lambda r: r["seq"]):
            latest[row["doc_id"]] = row
    return data, latest


def docs_bronze(p: Pipeline, airflow_run_id: str) -> dict:
    docs_dir = Path(p.settings.docs_dir)
    with p.lineage.run("docs_bronze", airflow_run_id, [f"files:{docs_dir.name}"]) as ctx:
        files = sorted(docs_dir.glob("*.json")) if docs_dir.exists() else []
        data, latest = _latest_bronze(p)
        seq = (max(data.column("seq").to_pylist()) + 1) if data is not None and data.num_rows else 1
        now_ms = int(utcnow().timestamp() * 1000)
        rows: list[dict] = []
        seen: set[str] = set()
        for f in files:
            raw = f.read_bytes()
            revision = hashlib.sha256(raw).hexdigest()
            text = raw.decode("utf-8", "replace")
            try:
                doc_id = str(json.loads(text).get("id") or f.stem)
            except (ValueError, AttributeError):
                doc_id = f.stem  # tệp hỏng: để docs_contract bắt, không làm sập pipeline
            seen.add(doc_id)
            prev = latest.get(doc_id)
            if prev is None or prev["op"] == "d" or prev["revision"] != revision:
                rows.append({"seq": seq, "doc_id": doc_id, "revision": revision, "op": "u",
                             "payload_json": text, "ingested_ms": now_ms})
        for doc_id, prev in latest.items():  # tài liệu bị gỡ khỏi nguồn
            if doc_id not in seen and prev["op"] != "d":
                rows.append({"seq": seq, "doc_id": doc_id, "revision": prev["revision"], "op": "d",
                             "payload_json": None, "ingested_ms": now_ms})
        if rows:
            p.lake.append(DOCS_BRONZE, pa.Table.from_pylist(rows, schema=BRONZE_SCHEMA))
        ctx["outputs"] = {DOCS_BRONZE: len(rows)}
        # còn việc dở: Silver hiện tại chưa được nhúng vào Qdrant (lần trước hỏng/422) -> DAG vẫn chạy tiếp
        embedded = (p.lake.get_json(DOCS_EMBED_STATE) or {}).get("silver_version")
        pending = (not rows) and (p.lake.version(DOCS_SILVER) is None or embedded != p.lake.version(DOCS_SILVER)) \
            and p.lake.version(DOCS_BRONZE) is not None
        return {"changed": bool(rows) or pending, "rows": len(rows), "files": len(files),
                "pending_embed": pending}


# --------------------------------------------------------------------------- silver
def _jx(field: str) -> str:
    return f"CASE WHEN json_valid(payload_json) THEN json_extract_string(payload_json, '$.{field}') END"


def docs_silver(p: Pipeline, airflow_run_id: str) -> dict:
    with p.lineage.run("docs_silver", airflow_run_id, [DOCS_BRONZE]) as ctx:
        data = p.lake.read(DOCS_BRONZE)
        if data is None:
            return {"changed": False, "reason": "chưa có tài liệu ở Bronze"}
        con = duckdb.connect()
        con.register("bronze", data)
        table = to_arrow(con.execute(f"""
            SELECT doc_id, {_jx('title')} AS title, {_jx('category')} AS category,
                   {_jx('min_role')} AS min_role, {_jx('content')} AS content, revision
            FROM (SELECT *, row_number() OVER (PARTITION BY doc_id ORDER BY seq DESC) AS rn FROM bronze)
            WHERE rn = 1 AND op <> 'd' ORDER BY doc_id"""))
        table = table.cast(SILVER_SCHEMA)
        changed, version = p.lake.write_if_changed(DOCS_SILVER, table, ["doc_id"])
        ctx["outputs"] = {DOCS_SILVER: table.num_rows}
        metrics.TABLE_ROWS.labels(DOCS_SILVER).set(table.num_rows)
        return {"changed": changed, "rows": table.num_rows, "version": version}


# --------------------------------------------------------------------------- contract
def docs_contract(p: Pipeline, airflow_run_id: str) -> dict:
    return p.contract_step(step="docs_contract", spec_file="documents.yaml", state_key=DOCS_CONTRACT_STATE,
                           views={"silver_documents": p.lake.read(DOCS_SILVER)},
                           versions={"documents": p.lake.version(DOCS_SILVER)},
                           airflow_run_id=airflow_run_id, inputs=[DOCS_SILVER])


# --------------------------------------------------------------------------- Qdrant + embedding
def point_id(doc_id: str) -> int:
    """Số xác định (uint63) suy ra từ doc_id."""
    return int.from_bytes(hashlib.sha256(doc_id.encode()).digest()[:8], "big") & 0x7FFFFFFFFFFFFFFF


class Qdrant:
    def __init__(self, url: str, api_key: str, collection: str, timeout: float = 30.0):
        self.collection = collection
        self.http = httpx.Client(base_url=url, headers={"api-key": api_key} if api_key else {}, timeout=timeout)

    def _check(self, r: httpx.Response) -> dict:
        if r.status_code >= 400:
            raise UpstreamError(f"Qdrant {r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:300]}")
        return r.json()

    def ensure_collection(self, dim: int) -> None:
        r = self.http.get(f"/collections/{self.collection}")
        if r.status_code == 200:
            size = r.json()["result"]["config"]["params"]["vectors"]["size"]
            if size == dim:
                self._ensure_indexes()
                return
            self._check(self.http.delete(f"/collections/{self.collection}"))  # sai số chiều: dựng lại
        elif r.status_code != 404:
            self._check(r)
        self._check(self.http.put(f"/collections/{self.collection}",
                                  json={"vectors": {"size": dim, "distance": "Cosine"}}))
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        for field in ("doc_id", "category", "min_role"):
            self._check(self.http.put(f"/collections/{self.collection}/index?wait=true",
                                      json={"field_name": field, "field_schema": "keyword"}))

    def existing(self) -> dict[int, str]:
        out: dict[int, str] = {}
        offset = None
        while True:
            body = {"limit": 500, "with_payload": ["revision"], "with_vector": False}
            if offset is not None:
                body["offset"] = offset
            res = self._check(self.http.post(f"/collections/{self.collection}/points/scroll", json=body))["result"]
            for pt in res["points"]:
                out[int(pt["id"])] = (pt.get("payload") or {}).get("revision", "")
            offset = res.get("next_page_offset")
            if offset is None:
                return out

    def upsert(self, points: list[dict]) -> None:
        self._check(self.http.put(f"/collections/{self.collection}/points?wait=true", json={"points": points}))

    def delete(self, ids: list[int]) -> None:
        self._check(self.http.post(f"/collections/{self.collection}/points/delete?wait=true",
                                   json={"points": ids}))

    def count(self) -> int:
        return self._check(self.http.post(f"/collections/{self.collection}/points/count",
                                          json={"exact": True}))["result"]["count"]


def embed_texts(p: Pipeline, texts: list[str]) -> list[list[float]]:
    """Gọi LiteLLM /v1/embeddings (alias `embed`) theo lô; kiểm số chiều."""
    if p._embedder:
        return p._embedder(texts)
    s = p.settings
    headers = {"Authorization": f"Bearer {s.embed_api_key}"} if s.embed_api_key else {}
    out: list[list[float]] = []
    with httpx.Client(base_url=s.litellm_url, headers=headers, timeout=120.0) as http:
        for i in range(0, len(texts), s.embed_batch):
            chunk = texts[i:i + s.embed_batch]
            last: Exception | None = None
            for attempt in range(4):
                try:
                    r = http.post("/v1/embeddings", json={"model": s.embed_model, "input": chunk})
                    if r.status_code >= 500 or r.status_code == 429:
                        raise UpstreamError(f"LiteLLM embeddings -> {r.status_code}: {r.text[:200]}")
                    if r.status_code >= 400:
                        raise UpstreamError(f"LiteLLM embeddings -> {r.status_code}: {r.text[:300]}")
                    data = sorted(r.json()["data"], key=lambda d: d["index"])
                    vectors = [d["embedding"] for d in data]
                    break
                except (httpx.HTTPError, UpstreamError) as exc:
                    last = exc
                    if isinstance(exc, UpstreamError) and "-> 4" in str(exc) and "429" not in str(exc):
                        raise
                    time.sleep(2 ** attempt)
            else:
                raise UpstreamError(f"không gọi được embedding sau 4 lần: {last}")
            if len(vectors) != len(chunk):
                raise UpstreamError(f"embedding trả {len(vectors)} vector cho {len(chunk)} văn bản")
            for v in vectors:
                if len(v) != s.embed_dim:
                    raise UpstreamError(f"embedding có {len(v)} chiều, cần {s.embed_dim}")
            out += vectors
    return out


def doc_text(row: dict) -> str:
    return f"{row['title']}\n{row['content']}"[:1500]


def docs_embed(p: Pipeline, airflow_run_id: str) -> dict:
    state = p.lake.get_json(DOCS_CONTRACT_STATE)
    current = {"documents": p.lake.version(DOCS_SILVER)}
    if not state or not state.get("ok") or state.get("versions") != current:
        raise PreconditionFailed("hợp đồng tài liệu chưa đạt cho phiên bản Silver hiện tại; không nạp Qdrant")
    with p.lineage.run("docs_embed", airflow_run_id, [DOCS_SILVER]) as ctx:
        docs = p.lake.read(DOCS_SILVER).to_pylist()
        qd = p._qdrant or Qdrant(p.settings.qdrant_url, p.settings.qdrant_api_key, p.settings.qdrant_collection)
        qd.ensure_collection(p.settings.embed_dim)
        existing = qd.existing()
        wanted = {point_id(d["doc_id"]): d for d in docs}
        todo = [(pid, d) for pid, d in wanted.items() if existing.get(pid) != d["revision"]]
        stale = [pid for pid in existing if pid not in wanted]
        if todo:
            vectors = embed_texts(p, [doc_text(d) for _, d in todo])
            batch = p.settings.embed_batch
            for i in range(0, len(todo), batch):
                qd.upsert([{"id": pid, "vector": vec, "payload": {**d, "indexed_at": utcnow().isoformat()}}
                           for (pid, d), vec in zip(todo[i:i + batch], vectors[i:i + batch])])
        if stale:
            qd.delete(stale)
        total = qd.count()
        p.lake.put_json(DOCS_EMBED_STATE, {"silver_version": current["documents"], "total": total,
                                            "embedded_at": utcnow().isoformat()})
        metrics.DOCS_INDEXED.set(total)
        ctx["outputs"] = {f"qdrant:{p.settings.qdrant_collection}": total}
        return {"changed": bool(todo or stale), "upserted": len(todo), "deleted": len(stale), "total": total}
