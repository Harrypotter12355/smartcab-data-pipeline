-- One row per driver: how often they were asked, how often they said yes, what they earned.
with attempts as (
    select
        driver_id,
        count(*) as assignment_requests,
        count(*) filter (where response = 'accepted') as accepted,
        count(*) filter (where response = 'rejected') as rejected,
        count(*) filter (where response = 'timeout')  as timeouts
    from {{ ref('stg_driver_assignments') }}
    group by 1
),

trips as (
    select
        driver_id,
        count(*) as completed_trips,
        sum(fare) as revenue,
        round(avg(fare), 2) as avg_fare,
        round(sum(duration_minutes), 2) as total_trip_minutes,
        round(avg(distance_km), 2) as avg_distance_km
    from {{ ref('fact_trips') }}
    group by 1
)

select
    d.driver_id,
    d.driver_name,
    d.vehicle_type,
    coalesce(a.assignment_requests, 0) as assignment_requests,
    coalesce(a.accepted, 0) as accepted,
    coalesce(a.rejected, 0) as rejected,
    coalesce(a.timeouts, 0) as timeouts,
    round(a.accepted::numeric / nullif(a.assignment_requests, 0), 3) as acceptance_rate,
    coalesce(t.completed_trips, 0) as completed_trips,
    coalesce(t.revenue, 0) as revenue,
    t.avg_fare,
    coalesce(t.total_trip_minutes, 0) as total_trip_minutes,
    round(coalesce(t.total_trip_minutes, 0) / 60, 2) as trip_hours,
    t.avg_distance_km
from {{ ref('dim_drivers') }} d
left join attempts a on a.driver_id = d.driver_id
left join trips t on t.driver_id = d.driver_id
