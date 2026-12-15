import os
from datetime import datetime, timezone
from uuid import uuid4

from common import request


async def record_chat(session, outcome):
    host = os.environ["LANGFUSE_HOST"]
    event_id = str(uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()
    await request(
        "POST", host.rstrip("/") + "/api/public/ingestion",
        auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]),
        json={"batch": [{"id": event_id, "type": "trace-create", "timestamp": timestamp,
                         "body": {"id": event_id, "name": "agent-chat", "sessionId": session,
                                  "timestamp": timestamp, "metadata": {"outcome": outcome}}}]},
    )
