"""DAG nền tảng, mỗi phút: CDC -> Bronze -> Silver -> hợp đồng -> Gold -> publish."""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator, ShortCircuitOperator

from pipeline_client import changed_callable, step_callable

default_args = {"owner": "data", "retries": 2, "retry_delay": timedelta(seconds=10)}

with DAG(
    dag_id="platform_pipeline",
    description="CDC -> Bronze -> Silver -> contract -> Gold -> publish",
    schedule="* * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    dagrun_timeout=timedelta(minutes=10),
    tags=["day28", "data"],
) as dag:
    cdc_to_bronze = ShortCircuitOperator(
        task_id="cdc_to_bronze", python_callable=changed_callable("bronze"))
    bronze_to_silver = PythonOperator(
        task_id="bronze_to_silver", python_callable=step_callable("silver"))
    contract_check = PythonOperator(
        task_id="contract_check", python_callable=step_callable("contract"))
    silver_to_gold = PythonOperator(
        task_id="silver_to_gold", python_callable=step_callable("gold"))
    publish = PythonOperator(
        task_id="publish", python_callable=step_callable("publish"))

    cdc_to_bronze >> bronze_to_silver >> contract_check >> silver_to_gold >> publish
