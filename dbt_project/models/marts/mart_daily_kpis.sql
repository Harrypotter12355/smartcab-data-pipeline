-- One row per day with the numbers a dashboard needs.
with bookings_by_day as (
    select
        created_at::date as booking_date,
        count(*) as total_bookings,
        count(*) filter (where status = 'cancelled')  as cancelled_bookings,
        count(*) filter (where status = 'unassigned') as unassigned_bookings
    from {{ ref('stg_bookings') }}
    group by 1
),

trips_by_day as (
    select
        trip_date,
        count(*) as completed_trips,
        sum(fare) as revenue,
        round(avg(fare), 2) as avg_fare,
        round(avg(duration_minutes), 2) as avg_duration_minutes
    from {{ ref('fact_trips') }}
    group by 1
)

select
    b.booking_date,
    b.total_bookings,
    coalesce(t.completed_trips, 0) as completed_trips,
    b.cancelled_bookings,
    b.unassigned_bookings,
    coalesce(t.revenue, 0) as revenue,
    t.avg_fare,
    t.avg_duration_minutes
from bookings_by_day b
left join trips_by_day t on t.trip_date = b.booking_date
order by b.booking_date
