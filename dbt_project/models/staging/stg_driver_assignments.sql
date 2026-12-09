-- EVERY assignment attempt: accepted, rejected and timeout.
select
    assignment_id,
    booking_id,
    driver_id,
    assigned_at,
    response
from {{ source('cab', 'driver_assignments') }}
