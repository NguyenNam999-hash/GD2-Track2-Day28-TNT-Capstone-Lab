"""DAG tài liệu, mỗi 10 phút: tệp chính sách -> Bronze -> Silver -> hợp đồng -> embedding -> Qdrant."""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, ShortCircuitOperator

from pipeline_client import changed_callable, step_callable

default_args = {"owner": "data", "retries": 2, "retry_delay": timedelta(seconds=30)}

with DAG(
    dag_id="documents_pipeline",
    description="Tài liệu chính sách -> Qdrant (embedding qua LiteLLM alias embed)",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    dagrun_timeout=timedelta(minutes=20),
    tags=["day28", "data"],
) as dag:
    docs_to_bronze = ShortCircuitOperator(
        task_id="docs_to_bronze", python_callable=changed_callable("docs_bronze"))
    docs_to_silver = PythonOperator(
        task_id="docs_to_silver", python_callable=step_callable("docs_silver"))
    docs_contract_check = PythonOperator(
        task_id="docs_contract_check", python_callable=step_callable("docs_contract"))
    docs_embed = PythonOperator(
        task_id="docs_embed", python_callable=step_callable("docs_embed"))

    docs_to_bronze >> docs_to_silver >> docs_contract_check >> docs_embed
