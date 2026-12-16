import json
import os
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from common import bearer, request


def gateway_headers(user, key):
    return {"x-litellm-api-key": f"Bearer {key}"} | {
        f"x-mcp-{name}-authorization": f"Bearer {user.token}"
        for name in ("data", "knowledge", "actions")
    }


async def gateway(user, callback):
    url = os.getenv("LITELLM_URL", "http://litellm:4000") + "/mcp"
    headers = gateway_headers(user, os.environ["LITELLM_VIRTUAL_KEY"])
    async with httpx.AsyncClient(headers=headers, timeout=60) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                return await callback(session)


async def catalog(user):
    async def discover(session):
        result = await session.list_tools()
        return {tool.name.rsplit("-", 1)[-1]: tool for tool in result.tools}

    return await gateway(user, discover)


async def call(user, name, args, definitions=None):
    if name == "run_python":
        return await request(
            "POST", os.getenv("SANDBOX_URL", "http://sandbox-runner:8000") + "/run",
            headers=bearer(os.environ["SANDBOX_TOKEN"]), json=args,
        )
    if name == "ask_research_agent":
        return await request(
            "POST", os.getenv("A2A_URL", "http://research-agent:8000"),
            headers=bearer(os.environ["A2A_TOKEN"]),
            timeout=float(os.getenv("A2A_TIMEOUT_SECONDS", "30")),
            json={"jsonrpc": "2.0", "id": str(uuid4()), "method": "message/send", "params": {
                "message": {"kind": "message", "role": "user", "messageId": str(uuid4()),
                            "parts": [{"kind": "text", "text": args["question"]}]},
                "configuration": {"blocking": True},
            }},
        )
    tools = definitions if definitions is not None else await catalog(user)

    async def invoke(session):
        result = await session.call_tool(tools[name].name, args)
        if result.isError:
            raise ValueError("Công cụ MCP báo lỗi")
        if result.structuredContent is not None:
            return result.structuredContent
        if len(result.content) == 1 and result.content[0].type == "text":
            return json.loads(result.content[0].text)
        raise ValueError("Công cụ MCP không trả dữ liệu JSON")

    return await gateway(user, invoke)


def local_tool(name, description, argument):
    return {
        "type": "function",
        "function": {"name": name, "description": description, "parameters": {
            "type": "object", "properties": {argument: {"type": "string"}},
            "required": [argument], "additionalProperties": False,
        }},
    }
