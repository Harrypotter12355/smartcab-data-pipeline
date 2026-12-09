select trip_id, fare
from {{ ref('fact_trips') }}
where fare <= 0
