-- Reconciliation: dbt's clean trips should equal the clean trips from the Python ETL.
-- "warn" (not "fail"): a mismatch usually just means the Python ETL has not run yet.
{{ config(severity='warn') }}

select dbt_count, etl_count
from (
    select
        (select count(*) from {{ ref('fact_trips') }}) as dbt_count,
        (select count(*) from {{ source('cab', 'analytics_fact_trips') }}) as etl_count
) counts
where dbt_count <> etl_count
