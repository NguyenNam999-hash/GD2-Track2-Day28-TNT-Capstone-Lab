"""API pipeline (FastAPI). Hợp đồng: docs/API-SPEC.md, mục "pipeline (28116, bearer PIPELINE_TOKEN)"."""
from __future__ import annotations

import logging
import secrets
import time
from contextlib import asynccontextmanager

from deltalake import DeltaTable
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from . import cdc, docs, metrics
from .config import Settings
from .core import Pipeline
from .errors import ContractViolation, PreconditionFailed, UpstreamError

log = logging.getLogger("pipeline")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

STEPS = {
    "bronze": cdc.bronze, "silver": cdc.silver, "contract": cdc.contract, "gold": cdc.gold,
    "publish": cdc.publish, "docs_bronze": docs.docs_bronze, "docs_silver": docs.docs_silver,
    "docs_contract": docs.docs_contract, "docs_embed": docs.docs_embed,
}
TABLES = ["bronze/cdc", "silver/accounts", "silver/orders", "silver/credit_requests", "silver/documents",
          "gold/account_facts", "gold/region_summary", "bronze/documents", "quarantine/cdc"]

pipeline: Pipeline | None = None


def get_pipeline() -> Pipeline:
    global pipeline
    if pipeline is None:
        pipeline = Pipeline(Settings())
    return pipeline


@asynccontextmanager
async def lifespan(_: FastAPI):
    p = get_pipeline()
    try:
        cdc.restore_gauges(p)
    except Exception:  # noqa: BLE001 - MinIO có thể chưa sẵn sàng; gauge sẽ cập nhật ở lần publish
        log.warning("không khôi phục được gauge từ manifest", exc_info=True)
    yield


app = FastAPI(title="vin-day28 pipeline", lifespan=lifespan)


def require_token(authorization: str | None = Header(default=None)) -> None:
    expected = get_pipeline().settings.pipeline_token
    supplied = (authorization or "").removeprefix("Bearer ").strip()
    if not authorization or not authorization.startswith("Bearer ") or not secrets.compare_digest(
            supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="thiếu hoặc sai bearer token",
                            headers={"WWW-Authenticate": "Bearer"})


class StepBody(BaseModel):
    airflow_run_id: str = Field(default="manual", max_length=200)


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"detail": "body không hợp lệ", "errors": exc.errors()[:5]})


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/steps/{step}", dependencies=[Depends(require_token)])
def run_step(step: str, body: StepBody | None = None):
    fn = STEPS.get(step)
    if fn is None:
        raise HTTPException(404, f"bước không tồn tại: {step}")
    p = get_pipeline()
    run = (body or StepBody()).airflow_run_id
    started = time.monotonic()
    outcome = "ok"
    try:
        with p.lock:
            result = fn(p, run)
        return {"step": step, **result}
    except ContractViolation as exc:
        outcome = "contract_violation"
        return JSONResponse(status_code=422, content={"step": step, "message": exc.message, "failed": exc.failed})
    except PreconditionFailed as exc:
        outcome = "precondition_failed"
        return JSONResponse(status_code=409, content={"step": step, "message": str(exc)})
    except UpstreamError as exc:
        outcome = "upstream_error"
        log.error("bước %s lỗi phụ thuộc: %s", step, exc)
        return JSONResponse(status_code=502, content={"step": step, "message": str(exc)})
    except Exception as exc:  # noqa: BLE001
        outcome = "error"
        log.exception("bước %s lỗi", step)
        return JSONResponse(status_code=500, content={"step": step, "message": f"{type(exc).__name__}: {exc}"})
    finally:
        metrics.STEPS.labels(step, outcome).inc()
        metrics.STEP_SECONDS.labels(step).observe(time.monotonic() - started)


def _published() -> dict:
    manifest = get_pipeline().lake.get_json(cdc.MANIFEST_KEY)
    if not manifest:
        raise HTTPException(404, "chưa có phiên bản Gold nào được công bố")
    return manifest


@app.get("/publication", dependencies=[Depends(require_token)])
def publication():
    return _published()


def _gold_rows(table: str, version_key: str) -> tuple[list[dict], int]:
    manifest = _published()
    version = manifest[version_key]
    data = get_pipeline().lake.read(table, version=version)
    if data is None:
        raise HTTPException(404, f"không đọc được {table}@{version}")
    return data.to_pylist(), version


@app.get("/facts/{account_id}", dependencies=[Depends(require_token)])
def facts(account_id: str):
    rows, version = _gold_rows("gold/account_facts", "gold_version")
    for row in rows:
        if row["account_id"] == account_id:
            return {**row, "gold_version": version}
    raise HTTPException(404, f"không có khách {account_id} ở Gold phiên bản {version}")


@app.get("/facts", dependencies=[Depends(require_token)])
def facts_list(limit: int = Query(50, ge=1, le=1000), region: str | None = None, segment: str | None = None):
    rows, version = _gold_rows("gold/account_facts", "gold_version")
    rows = [r for r in rows if (not region or r["region"] == region) and (not segment or r["segment"] == segment)]
    return {"gold_version": version, "count": len(rows), "facts": rows[:limit]}


@app.get("/gold/region_summary", dependencies=[Depends(require_token)])
def region_summary():
    rows, _ = _gold_rows("gold/region_summary", "region_summary_version")
    return {"gold_version": _published()["gold_version"], "regions": rows}


@app.get("/tables", dependencies=[Depends(require_token)])
def tables():
    p = get_pipeline()
    out = {}
    for name in TABLES:
        try:
            dt = DeltaTable(p.lake.uri(name), storage_options=p.lake.storage_options)
            out[name] = {"version": dt.version(),
                         "rows": dt.to_pyarrow_dataset().count_rows()}
        except Exception:  # noqa: BLE001 - bảng chưa tồn tại
            out[name] = None
    return out


@app.get("/lineage/events", dependencies=[Depends(require_token)])
def lineage_events(limit: int = Query(20, ge=1, le=500)):
    events = get_pipeline().lineage.recent(limit)
    return {"count": len(events), "events": events}


@app.get("/contracts/latest", dependencies=[Depends(require_token)])
def contracts_latest():
    lake = get_pipeline().lake
    return {"silver": lake.get_json("contracts/latest-contract.json"),
            "documents": lake.get_json("contracts/latest-docs_contract.json")}


@app.get("/metrics", dependencies=[Depends(require_token)])
def prometheus_metrics():
    return Response(generate_latest(metrics.REGISTRY), media_type=CONTENT_TYPE_LATEST)
