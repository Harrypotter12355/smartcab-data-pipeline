-- One row per driver (who they are and what they drive).
select
    driver_id,
    driver_name,
    status,
    vehicle_type,
    plate_number
from {{ ref('stg_drivers') }}
