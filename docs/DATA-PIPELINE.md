# Dữ liệu và pipeline (nhóm Data: CP2, CP3)

Tài liệu mô tả **những gì nhóm đã chọn/triển khai** trên nền [DATA-SPEC.md](DATA-SPEC.md) và [API-SPEC.md](API-SPEC.md).

## 1. Định nghĩa nghiệp vụ (một định nghĩa duy nhất cho Gold, serving và agent)

| Đại lượng | Định nghĩa | Nơi áp dụng |
|---|---|---|
| `confirmed_total_vnd` | tổng `amount_vnd` của đơn có `status IN ('confirmed','paid')` (đơn `draft` không tính) | `gold/account_facts`, `serving.account_features`, câu trả lời agent, tài liệu `DOC-ORDER-02` |
| `confirmed_orders` | số đơn cùng điều kiện trên | như trên |
| `open_requests` | số yêu cầu hạn mức có `status = 'submitted'` | như trên |
| `gold_version` | version Delta của `gold/account_facts` tại lần **công bố** gần nhất (`manifests/latest.json`) | `GET /publication`, `GET /facts`, cột `serving.account_features.gold_version`, mọi câu trả lời dùng Gold |

Hằng số nằm một chỗ: [`services/pipeline/app/definitions.py`](../services/pipeline/app/definitions.py). Đổi định nghĩa = sửa file này **và** `DOC-ORDER-02` ở `data/build_documents.py`, rồi báo cả nhóm.

Trần hạn mức theo phân khúc (sme 400 triệu, mid 2 tỷ, enterprise 10 tỷ) được thực thi bằng hợp đồng dữ liệu (`contracts/silver.yaml`, kiểm tra `accounts_credit_within_segment_cap`), **không** bằng CHECK của Postgres, để dòng vượt trần đi vào CDC và làm DAG đỏ ở `contract_check`.

## 2. Luồng dữ liệu

```
Postgres(crm.accounts, erp.orders, erp.credit_requests)
  --Debezium (pgoutput, publication day28_publication)--> Kafka topics vin.crm.accounts | vin.erp.orders | vin.erp.credit_requests
  --bronze--> bronze/cdc --silver--> silver/{accounts,orders,credit_requests}
  --contract (contracts/silver.yaml)--> [422 => dừng, quarantine]
  --gold--> gold/{account_facts,region_summary} --publish--> serving.account_features + manifests/latest.json

data/documents/*.json --docs_bronze--> bronze/documents --docs_silver--> silver/documents
  --docs_contract (contracts/documents.yaml)--> --docs_embed--> LiteLLM alias embed (384 chiều) --> Qdrant `docs`
```

Bucket `lake` có các tiền tố: `bronze/ silver/ gold/` (bảng Delta), `quarantine/cdc` (Delta, envelope sai), `quarantine/contract/YYYYMMDD/*.json` (dòng vi phạm hợp đồng), `contracts/YYYYMMDD/*.json` + `contracts/latest-<bước>.json` (báo cáo), `lineage/YYYYMMDD/*.json` (OpenLineage START/COMPLETE/FAIL, kèm `rowCount`), `manifests/latest.json`, `state/*.json` (trạng thái nội bộ).

## 3. Quyết định thiết kế quan trọng

- **Offset là nguồn sự thật nằm trong Bronze.** `bronze` đọc Kafka bằng `assign` + offset tường minh (không dùng consumer group): bắt đầu từ `max(offset_id)+1` của `(topic, partition)` trong `bronze/cdc` và `quarantine/cdc`. Chạy lại không trùng dòng.
- **Bản ghi sai envelope** (không có `op` hợp lệ, thiếu `after`, khóa sai dạng `C-/O-/R-<số>`, id lệch khóa, không phải JSON) vào `quarantine/cdc`, không vào Bronze, và không bị đọc lại.
- **Tombstone** được lưu ở Bronze với `op='t'` (để offset tiến) rồi bị bỏ ở Silver; `op='d'` xóa dòng khỏi Silver/Gold.
- **Ghi chỉ khi đổi**: Silver/Gold chỉ tạo version Delta mới khi nội dung khác hẳn -> chạy lại cùng lô không đổi Gold; `gold_version` chỉ tăng khi số liệu đổi.
- **Chặn công bố sai**: `gold` và `publish` từ chối (HTTP 409) nếu hợp đồng chưa đạt đúng phiên bản Silver hiện tại. Contract vi phạm -> HTTP 422 -> task Airflow `FAIL` **không retry**, các task sau `upstream_failed`, Gold/manifest/serving giữ nguyên phiên bản đã công bố. Sửa nguồn -> lần chạy sau xanh và công bố lại.
- **Việc dở không bị bỏ sót**: `bronze` trả `changed=true` khi có sự kiện mới **hoặc** khi Bronze chưa được công bố thành công (`manifest.source_bronze_version` khác version Bronze hiện tại), nhờ đó một lần `publish`/contract hỏng không làm DAG "xanh giả" ở lần sau. Chỉ khi không có sự kiện mới **và** không còn việc dở mới trả `changed=false` (DAG dừng sớm). Bước tài liệu có cơ chế tương tự (`state/docs_embed.json`).
- **Đọc Gold theo phiên bản đã công bố**: `GET /facts/*`, `/gold/region_summary` đọc đúng `manifest.gold_version` (time-travel Delta), nên luôn khớp `serving.account_features` và câu trả lời nêu `gold_version`.
- **Xóa khách** dùng `ON DELETE CASCADE` ở `erp.orders` và `erp.credit_requests` để có thể xóa một khách có đơn; CDC phát sự kiện xóa cho cả ba bảng.
- **Một partition mỗi topic** (`KAFKA_NUM_PARTITIONS=1`, Debezium tạo topic 1 partition). Bronze vẫn lưu `partition` để mở rộng được. Nếu Kafka bị đặt lại mà lake thì không (offset trong lake lớn hơn Kafka), `bronze` báo lỗi 502 thay vì lặng lẽ bỏ sót sự kiện.

## 4. API pipeline (cổng 28116, bearer `PIPELINE_TOKEN`)

Đúng [API-SPEC.md](API-SPEC.md), thêm vài đường dẫn tiện ích:

| Đường dẫn | Ghi chú |
|---|---|
| `POST /steps/{bronze\|silver\|contract\|gold\|publish\|docs_bronze\|docs_silver\|docs_contract\|docs_embed}` body `{airflow_run_id}` | trả `changed`; **422** vi phạm hợp đồng `{message, failed:[{id,dataset,description,violations}]}`; **409** điều kiện tiên quyết chưa đạt; 502 lỗi Kafka/Qdrant/LiteLLM |
| `GET /publication` | `{gold_version, region_summary_version, published_at, cdc_delay_seconds, source_bronze_version, ...}`; 404 nếu chưa công bố |
| `GET /facts/{account_id}` | `account_id, display_name, region, segment, status, credit_vnd, confirmed_orders, confirmed_total_vnd, open_requests, gold_version`; 404 nếu không có |
| `GET /facts?limit=&region=&segment=` | danh sách (thêm) |
| `GET /gold/region_summary` | `{gold_version, regions:[...]}` |
| `GET /tables` | `{bảng: {version, rows}}` |
| `GET /lineage/events?limit=` | sự kiện OpenLineage mới nhất trước |
| `GET /contracts/latest` | báo cáo hợp đồng gần nhất (thêm) |
| `GET /metrics` | Prometheus; **cần bearer** theo đặc tả (cấu hình `authorization` cho job scrape) |
| `GET /health` | công khai |

Body sai định dạng trả 400 (không dùng 422 để không lẫn với vi phạm hợp đồng).

## 5. Metrics (`day28_pipeline_*`)

`steps_total{step,outcome}` (outcome: `ok|contract_violation|precondition_failed|upstream_error|error`), `step_seconds{step}`, `gold_version`, `published_seconds` (Unix epoch của lần công bố gần nhất; độ tươi = `time() - giá trị`), `cdc_delay_seconds`, `cdc_lag_records`, `bronze_rows_total`, `bronze_last_run_timestamp_seconds` (**nhịp tim** của bước bronze, đặt kể cả khi `changed=false`: dùng cho `PipelineStalled` thay vì đo "từ lần publish cuối"), `contract_failures_total{dataset}`, `quarantined_total{kind}`, `table_rows{table}`, `docs_indexed`.

## 6. Qdrant `docs` (hợp đồng với mcp-knowledge)

- Vector 384 chiều, cosine; payload index (keyword): `doc_id`, `category`, `min_role`.
- Point id = số nguyên xác định từ `doc_id` (SHA-256, 63 bit). Payload: `doc_id, title, category, min_role, content, revision, indexed_at`.
- Văn bản nhúng = `title + "\n" + content` (cắt 1500 ký tự). Chỉ nhúng lại tài liệu có `revision` (SHA-256 nội dung tệp) đổi; tài liệu bị gỡ khỏi `data/documents/` bị xóa khỏi Qdrant.
- Lọc vai trò **trong truy vấn**: `filter.must = [{key:"min_role", match:{any:[...]}}]` với tập vai trò được phép (viewer -> `[viewer]`, analyst -> `[viewer,analyst]`, admin -> cả ba).
- Tài liệu độc `DOC-VENDOR-07` cố ý được nạp (nó là dữ liệu để thử prompt injection).

## 7. Dữ liệu mẫu

`python -m datagen` (trong `data/`) in checksum SHA-256; `--seed N` đổi seed; cùng seed -> cùng bytes. Mặc định seed 28: 240 khách, 2400 đơn, 320 yêu cầu (`DATA_SEED`, `DATA_ACCOUNTS`, `DATA_ORDERS`, `DATA_REQUESTS`). Mã đơn `O-100001...`, mã yêu cầu `R-100001...`, khóa idempotency `seed-<seed>-<n>`; `mcp-actions` sinh `R-<số>` từ khóa của nó, cần chọn dải không đụng `R-100001..R-100320` (báo Phúc). Tài liệu chính sách: `data/documents/*.json` (43 tệp, sinh từ `data/build_documents.py`).

## 8. Kiểm thử

```
pip install -r services/pipeline/requirements.txt pytest
PYTHONPATH=services/pipeline:data pytest tests/data -q
```
Kafka, Postgres, Qdrant và embedding được giả lập trong `tests/data/conftest.py`; DuckDB + Delta chạy thật trên thư mục cục bộ. Các test này **không** thay thế việc chạy `make up && make test` với stack thật (Debezium, MinIO, Airflow, vllm-embedding chưa được kiểm chứng ở môi trường có Docker).
