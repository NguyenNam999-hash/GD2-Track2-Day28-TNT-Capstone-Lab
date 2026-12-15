"""Metrics Prometheus của pipeline (tiền tố day28_pipeline_)."""
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

REGISTRY = CollectorRegistry()

STEPS = Counter("day28_pipeline_steps_total", "Số lần chạy mỗi bước theo kết quả",
                ["step", "outcome"], registry=REGISTRY)
STEP_SECONDS = Histogram("day28_pipeline_step_seconds", "Thời gian chạy mỗi bước", ["step"],
                         buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120), registry=REGISTRY)
GOLD_VERSION = Gauge("day28_pipeline_gold_version", "Phiên bản Gold (account_facts) đã công bố",
                     registry=REGISTRY)
PUBLISHED_SECONDS = Gauge("day28_pipeline_published_seconds",
                          "Mốc thời gian (Unix epoch, giây) của lần công bố Gold gần nhất; "
                          "độ tuổi = time() - giá trị này", registry=REGISTRY)
CDC_DELAY = Gauge("day28_pipeline_cdc_delay_seconds",
                  "Độ trễ CDC của lô sự kiện gần nhất: lúc nhận vào Bronze trừ lúc xảy ra ở nguồn",
                  registry=REGISTRY)
BRONZE_HEARTBEAT = Gauge("day28_pipeline_bronze_last_run_timestamp_seconds",
                         "Mốc Unix epoch lần chạy bước bronze thành công gần nhất (nhịp tim, kể cả changed=false)",
                         registry=REGISTRY)
BRONZE_ROWS = Counter("day28_pipeline_bronze_rows_total", "Số dòng đã nối vào Bronze", registry=REGISTRY)
QUARANTINED = Counter("day28_pipeline_quarantined_total", "Số bản ghi bị cách ly", ["kind"],
                      registry=REGISTRY)
CONTRACT_FAILURES = Counter("day28_pipeline_contract_failures_total", "Số lần vi phạm hợp đồng dữ liệu",
                            ["dataset"], registry=REGISTRY)
CDC_LAG = Gauge("day28_pipeline_cdc_lag_records", "Số bản ghi Kafka chưa được nạp vào Bronze",
                registry=REGISTRY)
TABLE_ROWS = Gauge("day28_pipeline_table_rows", "Số dòng của bảng Delta ở lần ghi gần nhất", ["table"],
                   registry=REGISTRY)
DOCS_INDEXED = Gauge("day28_pipeline_docs_indexed", "Số tài liệu trong Qdrant sau lần nhúng gần nhất",
                     registry=REGISTRY)
