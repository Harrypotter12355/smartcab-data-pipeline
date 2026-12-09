-- Returns bad rows. If it returns ANY row, the test fails.
select trip_id, started_at, ended_at
from {{ ref('fact_trips') }}
where ended_at <= started_at
