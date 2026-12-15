import os
from datetime import datetime, timezone
from uuid import uuid4

from common import request


async def record_chat(session, outcome, tools=None):
    host = os.environ["LANGFUSE_HOST"]
    trace_id = str(uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()
    batch = [{"id": str(uuid4()), "type": "trace-create", "timestamp": timestamp,
              "body": {"id": trace_id, "name": "agent-chat", "sessionId": session,
                       "timestamp": timestamp, "metadata": {"outcome": outcome}}}]
    for name in tools or []:
        batch.append({
            "id": str(uuid4()), "type": "span-create", "timestamp": timestamp,
            "body": {"id": str(uuid4()), "traceId": trace_id, "name": f"tool:{name}",
                     "startTime": timestamp, "endTime": timestamp,
                     "metadata": {"tool": name, "sessionId": session}},
        })
    await request(
        "POST", host.rstrip("/") + "/api/public/ingestion",
        auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]),
        json={"batch": batch},
    )
