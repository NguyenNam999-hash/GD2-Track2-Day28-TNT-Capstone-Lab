"""Kiểm chứng bonus trên stack đang chạy. Dùng biến môi trường của lab."""
import argparse
import os
import subprocess
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx


def wait_for(check, timeout):
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        result = check()
        if result:
            return result, round(time.monotonic() - start, 1)
        time.sleep(2)
    raise RuntimeError(f"Quá thời gian chờ {timeout}s")


def linked_generation(trace):
    observations = {item["id"]: item for item in trace["observations"]}
    for item in observations.values():
        if item.get("type", "").upper() != "GENERATION" or not item.get("model"):
            continue
        visited = set()
        parent_id = item.get("parentObservationId")
        while parent_id in observations and parent_id not in visited:
            visited.add(parent_id)
            parent = observations[parent_id]
            if parent.get("name") == "agent-chat":
                return item
            parent_id = parent.get("parentObservationId")


def trace_or_sandbox(mode):
    base = os.getenv("AGENT_PUBLIC_URL", "http://127.0.0.1:28101")
    with httpx.Client(base_url=base, timeout=180) as agent:
        login = agent.post("/auth/login", json={
            "username": "analyst", "password": os.environ["ANALYST_PASSWORD"],
        })
        login.raise_for_status()
        agent.headers["Authorization"] = "Bearer " + login.json()["access_token"]
        if mode == "gvisor":
            probe = agent.get("/sandbox/probe")
            probe.raise_for_status()
            result = agent.post("/tools/call", json={
                "tool": "run_python", "args": {"code": "print(6 * 7)"},
            })
            result.raise_for_status()
            output = result.json()["result"]
            if probe.json()["runtime"] != "runsc" or output["runtime"] != "runsc":
                raise RuntimeError("Sandbox chưa dùng runsc")
            if output["exit_code"] != 0 or output["stdout"].strip() != "42":
                raise RuntimeError("Chương trình kiểm chứng thất bại")
            print(f"PASS gVisor kernel={probe.json()['kernel']} runtime=runsc stdout=42")
            return

        thread = uuid4().hex
        chat = agent.post("/chat", json={"thread_id": thread, "message": "Trả lời ngắn: 6 nhân 7 bằng mấy?"})
        chat.raise_for_status()

    host = os.getenv("LANGFUSE_PUBLIC_URL", "http://127.0.0.1:28109")
    auth = (os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"])
    with httpx.Client(base_url=host, auth=auth, timeout=10) as langfuse:
        def lookup():
            response = langfuse.get("/api/public/traces", params={"sessionId": f"analyst:{thread}"})
            response.raise_for_status()
            for trace in response.json()["data"]:
                details = langfuse.get(f"/api/public/traces/{trace['id']}")
                details.raise_for_status()
                generation = linked_generation(details.json())
                if generation:
                    return trace["id"], generation["id"]

        (trace_id, generation), seconds = wait_for(lookup, 90)
    print(f"PASS traceparent trace={trace_id} generation={generation} wait_seconds={seconds}")


def qwen():
    base = os.getenv("LITELLM_URL_LOCAL", "http://127.0.0.1:28108")
    headers = {"Authorization": "Bearer " + os.environ["LITELLM_MASTER_KEY"]}
    model = os.getenv("QWEN_MODEL", "qwen2.5:1.5b")
    with httpx.Client(base_url=base, headers=headers, timeout=180) as gateway:
        configured = gateway.get("/model/info")
        configured.raise_for_status()
        routes = {item["litellm_params"]["model"] for item in configured.json()["data"]
                  if item["model_name"] == "llm"}
        if routes != {f"ollama_chat/{model}"}:
            raise RuntimeError("Alias llm chưa trỏ riêng tới Qwen cục bộ")
        response = gateway.post("/v1/chat/completions", json={
            "model": "llm", "messages": [{"role": "user", "content": "Reply with the word OK."}],
        })
        response.raise_for_status()
        if not response.json()["choices"][0]["message"]["content"].strip():
            raise RuntimeError("Qwen trả lời rỗng")
        tool_response = gateway.post("/v1/chat/completions", json={
            "model": "llm",
            "messages": [{"role": "user", "content": "Call get_number with number 42. Do not answer in plain text."}],
            "tools": [{"type": "function", "function": {
                "name": "get_number", "description": "Return the requested number",
                "parameters": {"type": "object", "properties": {"number": {"type": "integer"}},
                               "required": ["number"]},
            }}],
        })
        tool_response.raise_for_status()
        tools = tool_response.json()["choices"][0]["message"].get("tool_calls") or []
        if not any(item["function"]["name"] == "get_number" for item in tools):
            raise RuntimeError("Qwen chưa gọi được công cụ qua LiteLLM")
    print(f"PASS Qwen model={model} tool=get_number seconds={response.elapsed.total_seconds():.2f}")


def chaos(compose_args):
    compose = ["docker", "compose", *compose_args, "--profile", "*"]
    host = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:28106")
    with httpx.Client(base_url=host, timeout=8) as prom:
        def query(expression):
            response = prom.get("/api/v1/query", params={"query": expression})
            response.raise_for_status()
            return response.json()["data"]["result"]

        def firing():
            return query('ALERTS{alertname="ScrapeDown",job="research-agent",alertstate="firing"}')

        def up():
            return bool(query('up{job="research-agent"} == 1'))

        if not up() or firing():
            raise RuntimeError("Cần research-agent đang healthy và ScrapeDown đang tắt")
        print(f"Bắt đầu chaos UTC {datetime.now(timezone.utc).isoformat()}", flush=True)
        try:
            subprocess.run([*compose, "stop", "research-agent"], check=True)
            _, detection = wait_for(firing, 180)
            print(f"ScrapeDown firing after_seconds={detection}", flush=True)
        finally:
            subprocess.run([*compose, "start", "research-agent"], check=True)
        _, recovery = wait_for(lambda: up() and not firing(), 120)
        print(f"PASS chaos recovery_seconds={recovery} target_up=1 alert_cleared=true")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["trace", "gvisor", "qwen", "chaos"])
    parser.add_argument("-f", "--file", action="append", default=[])
    parser.add_argument("-p", "--project-name")
    options = parser.parse_args()
    if options.mode == "chaos":
        args = [item for filename in options.file for item in ("-f", filename)]
        if options.project_name:
            args += ["-p", options.project_name]
        chaos(args)
    elif options.mode == "qwen":
        qwen()
    else:
        trace_or_sandbox(options.mode)


if __name__ == "__main__":
    main()
