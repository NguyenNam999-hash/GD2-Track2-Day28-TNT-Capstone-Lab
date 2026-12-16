import asyncio
import os
import time
from contextlib import closing

import docker
from docker.errors import APIError, NotFound
from fastapi import FastAPI, Header, HTTPException
from prometheus_client import Counter, generate_latest, CONTENT_TYPE_LATEST
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from common import check_secret

app = FastAPI()
runs = Counter("day28_sandbox_runs_total", "Kết quả chạy Python", ["outcome"])
slots = asyncio.Semaphore(2)
IMAGE = "python:3.12-slim"
TIMEOUT = 10


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=8000)


def runtime(client):
    preferred = os.getenv("SANDBOX_RUNTIME", "auto")
    available = client.info().get("Runtimes", {})
    if preferred == "auto":
        return "runsc" if "runsc" in available else "runc"
    if preferred not in {"runsc", "runc"} or preferred not in available:
        raise docker.errors.DockerException("Runtime sandbox đã chọn không khả dụng")
    return preferred


def execute(code):
    start = time.monotonic()
    with closing(docker.from_env(timeout=15)) as client:
        selected = runtime(client)
        container = client.containers.create(
            IMAGE, ["/usr/local/bin/python", "-I", "-B", "-c", code], runtime=selected,
            network_disabled=True, network_mode="none", read_only=True, user="65534:65534",
            cap_drop=["ALL"], security_opt=["no-new-privileges:true"], pids_limit=128 if selected == "runsc" else 32,
            mem_limit="128m", memswap_limit="128m", nano_cpus=500_000_000,
            tmpfs={"/tmp": "rw,noexec,nosuid,nodev,size=16m"}, init=True,
            log_config=docker.types.LogConfig(type="local", config={"max-size": "64k", "max-file": "1", "compress": "false"}),
        )
        timed_out = False
        try:
            container.start()
            deadline = time.monotonic() + TIMEOUT
            while True:
                container.reload()
                state = container.attrs["State"]
                if not state["Running"]:
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    try:
                        container.kill()
                    except APIError as exc:
                        if exc.status_code != 409:
                            raise
                time.sleep(0.05)
            stdout = container.logs(stdout=True, stderr=False, tail=100)
            stderr = container.logs(stdout=False, stderr=True, tail=100)
            return dict(exit_code=state["ExitCode"], oom_killed=state["OOMKilled"],
                        timed_out=timed_out, runtime=selected, seconds=time.monotonic() - start,
                        stdout=stdout[-16000:].decode(errors="replace"),
                        stderr=stderr[-16000:].decode(errors="replace"))
        finally:
            try:
                container.remove(force=True, v=True)
            except NotFound:
                pass


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/probe")
def probe(authorization: str | None = Header(default=None)):
    check_secret(authorization, "SANDBOX_TOKEN")
    try:
        with closing(docker.from_env(timeout=5)) as client:
            return {"kernel": client.info()["KernelVersion"], "runtime": runtime(client)}
    except docker.errors.DockerException as exc:
        raise HTTPException(503, "Runtime sandbox chưa sẵn sàng") from exc


@app.post("/run")
async def run(body: Run, authorization: str | None = Header(default=None)):
    check_secret(authorization, "SANDBOX_TOKEN")
    async with slots:
        try:
            result = await asyncio.to_thread(execute, body.code)
        except docker.errors.DockerException as exc:
            runs.labels("error").inc()
            raise HTTPException(502, "Không chạy được container sandbox") from exc
    outcome = "timeout" if result["timed_out"] else ("ok" if result["exit_code"] == 0 else "error")
    runs.labels(outcome).inc()
    return result
