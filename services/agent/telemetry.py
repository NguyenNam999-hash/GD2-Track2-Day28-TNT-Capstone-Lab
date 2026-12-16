from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from uuid import uuid4

from common import request


def now():
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ChatTrace:
    trace_id: str = field(default_factory=lambda: uuid4().hex)
    span_id: str = field(default_factory=lambda: uuid4().hex[:16])
    started: str = field(default_factory=now)

    @property
    def headers(self):
        return {"traceparent": f"00-{self.trace_id}-{self.span_id}-01"}


async def record_chat(trace, session, outcome, tools):
    host = os.environ["LANGFUSE_HOST"]
    timestamp = now()
    batch = [
        {"id": str(uuid4()), "type": "trace-create", "timestamp": timestamp,
         "body": {"id": trace.trace_id, "name": "agent-chat", "sessionId": session,
                  "timestamp": trace.started, "metadata": {"outcome": outcome}}},
        {"id": str(uuid4()), "type": "span-create", "timestamp": timestamp,
         "body": {"id": trace.span_id, "traceId": trace.trace_id, "name": "agent-chat",
                  "startTime": trace.started, "endTime": timestamp}},
    ]
    for name in tools:
        batch.append({
            "id": str(uuid4()), "type": "span-create", "timestamp": timestamp,
            "body": {"id": uuid4().hex[:16], "traceId": trace.trace_id, "name": f"tool:{name}",
                     "parentObservationId": trace.span_id, "startTime": timestamp,
                     "endTime": timestamp, "metadata": {"tool": name, "sessionId": session}},
        })
    await request(
        "POST", host.rstrip("/") + "/api/public/ingestion",
        auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]),
        json={"batch": batch},
    )
