-- One row per BOOKING (completed, cancelled, unassigned...). Use it for demand analysis.
with bookings as (
    select * from {{ ref('stg_bookings') }}
),

attempts as (
    select
        booking_id,
        count(*) as driver_attempts,
        count(*) filter (where response <> 'accepted') as failed_attempts
    from {{ ref('stg_driver_assignments') }}
    group by 1
),

accepted as (
    select booking_id, driver_id from {{ ref('stg_accepted_assignments') }}
)

select
    b.booking_id,
    b.customer_id,
    a.driver_id,
    b.vehicle_type,
    b.pickup_address,
    b.destination_address,
    b.status as booking_status,
    b.created_at,
    b.created_at::date as booking_date,
    extract(hour from b.created_at)::int as booking_hour,
    extract(isodow from b.created_at)::int as weekday_number,   -- 1 = Monday ... 7 = Sunday
    to_char(b.created_at, 'Dy') as weekday_name,
    coalesce(att.driver_attempts, 0) as driver_attempts,
    coalesce(att.failed_attempts, 0) as failed_attempts
from bookings b
left join accepted a on a.booking_id = b.booking_id
left join attempts att on att.booking_id = b.booking_id
