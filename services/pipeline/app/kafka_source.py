"""Nguồn sự kiện CDC. `KafkaSource` đọc Kafka bằng assign + offset tường minh (không dùng group/commit):
trạng thái "đã đọc tới đâu" nằm trong Delta Bronze, không nằm trong Kafka."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Msg:
    topic: str
    partition: int
    offset: int
    key: bytes | None
    value: bytes | None
    timestamp_ms: int


class EventSource(Protocol):
    def end_offsets(self, topics: list[str]) -> dict[tuple[str, int], int]:
        """{(topic, partition): offset kế tiếp sẽ được ghi} chỉ gồm topic đã tồn tại."""

    def read(self, starts: dict[tuple[str, int], int], max_records: int) -> list[Msg]:
        """Đọc từ offset `start` (gồm) tới cuối hiện tại của mỗi partition."""


class KafkaSource:
    def __init__(self, bootstrap: str):
        from confluent_kafka import Consumer
        self._conf = {
            "bootstrap.servers": bootstrap,
            "group.id": "day28-pipeline-readonly",  # chỉ để thỏa yêu cầu của client, không commit
            "enable.auto.commit": False,
            "enable.partition.eof": False,
            "auto.offset.reset": "earliest",
        }
        self._Consumer = Consumer

    def _consumer(self):
        return self._Consumer(self._conf)

    def end_offsets(self, topics: list[str]) -> dict[tuple[str, int], int]:
        from confluent_kafka import TopicPartition
        c = self._consumer()
        try:
            md = c.list_topics(timeout=10)
            out: dict[tuple[str, int], int] = {}
            for t in topics:
                tm = md.topics.get(t)
                if tm is None or tm.error is not None:
                    continue
                for p in tm.partitions:
                    _, high = c.get_watermark_offsets(TopicPartition(t, p), timeout=10)
                    out[(t, p)] = high
            return out
        finally:
            c.close()

    def read(self, starts: dict[tuple[str, int], int], max_records: int) -> list[Msg]:
        from confluent_kafka import TopicPartition
        if not starts:
            return []
        c = self._consumer()
        try:
            ends = {}
            for (t, p) in starts:
                low, high = c.get_watermark_offsets(TopicPartition(t, p), timeout=10)
                ends[(t, p)] = high
            begin = {tp: max(start, 0) for tp, start in starts.items()}
            wanted = {tp: (begin[tp], ends[tp]) for tp in starts if ends[tp] > begin[tp]}
            if not wanted:
                return []
            c.assign([TopicPartition(t, p, off) for (t, p), (off, _) in wanted.items()])
            out: list[Msg] = []
            done: set[tuple[str, int]] = set()
            idle_since = time.monotonic()
            while len(out) < max_records and len(done) < len(wanted):
                batch = c.consume(num_messages=500, timeout=2.0)
                if not batch:
                    if time.monotonic() - idle_since > 15:
                        break  # broker không trả thêm: lần sau đọc tiếp từ offset đã ghi
                    continue
                idle_since = time.monotonic()
                for m in batch:
                    if m.error():
                        raise RuntimeError(f"Kafka lỗi: {m.error()}")
                    tp = (m.topic(), m.partition())
                    if tp not in wanted or m.offset() >= wanted[tp][1]:
                        done.add(tp)
                        continue
                    out.append(Msg(m.topic(), m.partition(), m.offset(), m.key(), m.value(), m.timestamp()[1]))
                    if m.offset() >= wanted[tp][1] - 1:
                        done.add(tp)
            return out
        finally:
            c.close()
