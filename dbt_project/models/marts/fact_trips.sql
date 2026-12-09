-- One row per CLEAN trip. Bad trips (missing/negative fare, bad times) are left out.
-- This is the same logic as your Python ETL, written in SQL.
with trips as (
    select * from {{ ref('stg_trips') }}
),

bookings as (
    select * from {{ ref('stg_bookings') }}
),

assignments as (
    select * from {{ ref('stg_accepted_assignments') }}
)

select
    t.trip_id,
    t.booking_id,
    b.customer_id,
    a.driver_id,
    b.vehicle_type,
    b.pickup_address,
    b.destination_address,
    round((
        2 * 6371 * asin(sqrt(
            power(sin(radians(b.dest_lat - b.pickup_lat) / 2), 2)
            + cos(radians(b.pickup_lat)) * cos(radians(b.dest_lat))
              * power(sin(radians(b.dest_lng - b.pickup_lng) / 2), 2)
        ))
    )::numeric, 2) as distance_km,
    t.started_at,
    t.ended_at,
    round((extract(epoch from (t.ended_at - t.started_at)) / 60)::numeric, 2) as duration_minutes,
    t.fare,
    b.status as booking_status,
    t.started_at::date as trip_date,
    extract(hour from t.started_at)::int as trip_hour
from trips t
join bookings b on b.booking_id = t.booking_id
join assignments a on a.booking_id = t.booking_id
where t.fare is not null
  and t.fare > 0
  and t.started_at is not null
  and t.ended_at is not null
  and t.ended_at > t.started_at
  and t.ended_at <= t.started_at + interval '8 hours'
