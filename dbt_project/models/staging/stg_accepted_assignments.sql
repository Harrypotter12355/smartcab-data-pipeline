-- Only the attempt where the driver said yes (rejected / timeout rows are left out).
select
    booking_id,
    driver_id,
    assigned_at
from {{ source('cab', 'driver_assignments') }}
where response = 'accepted'
