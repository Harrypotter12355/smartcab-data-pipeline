select
    d.driver_id,
    d.name as driver_name,
    d.status,
    v.vehicle_type,
    v.plate_number
from {{ source('cab', 'drivers') }} d
left join {{ source('cab', 'vehicles') }} v on v.driver_id = d.driver_id
