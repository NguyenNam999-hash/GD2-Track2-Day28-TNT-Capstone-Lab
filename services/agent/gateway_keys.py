"""Một lần khi khởi tạo stack: cấp virtual key riêng và ghi vào vị trí nhận qua đối số."""
import argparse
import os
from pathlib import Path

import httpx

from common import bearer

KEY_CONFIG = {
    "agent-api": (["llm"], 1.0, ["data", "knowledge", "actions"]),
    "research-agent": (["llm"], 0.5, ["knowledge"]),
    "mcp-knowledge": (["embed"], 0.25, []),
    "pipeline": (["embed"], 0.5, []),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=KEY_CONFIG)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    if options.output.exists():
        return
    models, budget, servers = KEY_CONFIG[options.service]
    url = os.getenv("LITELLM_URL", "http://litellm:4000")
    with httpx.Client(base_url=url, headers=bearer(os.environ["LITELLM_MASTER_KEY"]), timeout=30) as client:
        response = client.get("/v1/mcp/server") if servers else None
        permissions = {}
        if response is not None:
            response.raise_for_status()
            records = response.json()
            by_name = {item["server_name"]: item["server_id"] for item in records}
            permissions = {"object_permission": {"mcp_servers": [by_name[name] for name in servers]}}
        created = client.post("/key/generate", json={
            "key_alias": options.service, "models": models,
            "max_budget": budget, "budget_duration": "1d", **permissions,
        })
        created.raise_for_status()
    descriptor = os.open(options.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as output:
        output.write("LITELLM_VIRTUAL_KEY=" + created.json()["key"] + "\n")


if __name__ == "__main__":
    main()
