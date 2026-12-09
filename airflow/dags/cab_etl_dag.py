"""Smart Cab pipeline, scheduled by Airflow.

  seed_if_empty -> simulate_new_bookings -> run_etl -> dbt_run -> dbt_test

Each box is a "task". An arrow means "start only after the previous task succeeded".
If a task fails, Airflow retries it twice (1 minute apart) and keeps the log.
"""
from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

PROJECT = "/opt/airflow/project"
DBT = "/home/airflow/dbt_venv/bin/dbt"
DBT_SETUP = (
    "export DBT_TARGET_PATH=/tmp/dbt_target DBT_LOG_PATH=/tmp/dbt_logs "
    "DBT_SEND_ANONYMOUS_USAGE_STATS=False && "
    f"cd {PROJECT}/dbt_project && "
)

default_args = {
    "owner": "data-engineer",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
}

with DAG(
    dag_id="smart_cab_pipeline",
    description="Seed -> simulate -> ETL -> dbt run -> dbt test",
    start_date=datetime(2026, 10, 1),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["smart-cab"],
) as dag:

    seed_if_empty = BashOperator(
        task_id="seed_if_empty",
        bash_command=f"cd {PROJECT} && python -m scripts.seed_if_empty",
    )

    simulate_new_bookings = BashOperator(
        task_id="simulate_new_bookings",
        bash_command=f"cd {PROJECT} && python -m scripts.simulate_trips --new 20",
    )

    run_etl = BashOperator(
        task_id="run_etl",
        bash_command=f"cd {PROJECT} && python -m etl.etl_pipeline",
    )

    dbt_run = BashOperator(
        task_id="dbt_run",
        bash_command=DBT_SETUP + f"{DBT} run --profiles-dir profiles_docker",
    )

    dbt_test = BashOperator(
        task_id="dbt_test",
        bash_command=DBT_SETUP + f"{DBT} test --profiles-dir profiles_docker",
    )

    seed_if_empty >> simulate_new_bookings >> run_etl >> dbt_run >> dbt_test
