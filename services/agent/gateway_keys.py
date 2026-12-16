"""Một lần khi khởi tạo stack: cấp virtual key riêng và ghi vào vị trí nhận qua đối số."""
import argparse
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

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
    models, budget, servers = KEY_CONFIG[options.service]
    url = os.getenv("LITELLM_URL", "http://litellm:4000")
    owner = 10001 if options.service == "pipeline" else 0
    if options.output.is_file():
        _, _, token = options.output.read_text(encoding="utf-8").strip().partition("=")
        if token:
            response = httpx.get(url + "/v1/models", headers=bearer(token), timeout=10)
            if response.is_success:
                existing = options.output.stat()
                if existing.st_uid != owner:
                    os.chown(options.output, owner, -1)
                if stat.S_IMODE(existing.st_mode) != 0o600:
                    options.output.chmod(0o600)
                status = "ok" if existing.st_uid == owner and stat.S_IMODE(existing.st_mode) == 0o600 else "changed"
                print(f"key {status}: {options.service}")
                return
            if response.status_code not in {401, 403}:
                response.raise_for_status()
    output = NamedTemporaryFile(mode="w", encoding="utf-8", dir=options.output.parent, delete=False)
    temp = Path(output.name)
    try:
        with output:
            with httpx.Client(base_url=url, headers=bearer(os.environ["LITELLM_MASTER_KEY"]), timeout=30) as client:
                payload = {"key_alias": options.service, "models": models,
                           "max_budget": budget, "budget_duration": "1d"}
                if servers:
                    response = client.get("/v1/mcp/server")
                    response.raise_for_status()
                    by_name = {item["server_name"]: item["server_id"] for item in response.json()}
                    payload["object_permission"] = {"mcp_servers": [by_name[name] for name in servers]}
                created = client.post("/key/generate", json=payload)
                if created.status_code == 400 and created.json().get("error", {}).get("param") == "key_alias":
                    payload["key_alias"] = f"{options.service}-{uuid4().hex[:8]}"
                    created = client.post("/key/generate", json=payload)
                created.raise_for_status()
                output.write("LITELLM_VIRTUAL_KEY=" + created.json()["key"] + "\n")
        os.chown(temp, owner, -1)
        temp.replace(options.output)
        print(f"key changed: {options.service}")
    finally:
        temp.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
