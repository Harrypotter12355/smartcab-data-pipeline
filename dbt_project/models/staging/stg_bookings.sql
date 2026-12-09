select
    booking_id,
    customer_id,
    pickup_address,
    pickup_lat,
    pickup_lng,
    destination_address,
    dest_lat,
    dest_lng,
    vehicle_type,
    status,
    created_at
from {{ source('cab', 'bookings') }}
