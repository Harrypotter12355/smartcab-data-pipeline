-- Raw trips, including the bad ones. Cleaning happens later in fact_trips.
select
    trip_id,
    booking_id,
    started_at,
    ended_at,
    fare
from {{ source('cab', 'trips') }}
