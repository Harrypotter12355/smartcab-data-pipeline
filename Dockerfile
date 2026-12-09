# Airflow image + dbt (dbt lives in its own virtual environment so it can't clash with Airflow's libraries)
FROM apache/airflow:3.1.5

RUN pip install --no-cache-dir psycopg2-binary

RUN python -m venv /home/airflow/dbt_venv \
 && /home/airflow/dbt_venv/bin/pip install --no-cache-dir "dbt-core>=1.8,<2" dbt-postgres
