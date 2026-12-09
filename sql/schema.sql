-- Smart Cab schema (Phase 2). Re-running this file RESETS all tables (dev only).
DROP TABLE IF EXISTS trip_events, trips, driver_assignments, bookings, vehicles, drivers, customers CASCADE;

CREATE TABLE customers (
    customer_id SERIAL PRIMARY KEY,
    name        VARCHAR(100) NOT NULL,
    phone       VARCHAR(20),
    created_at  TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE drivers (
    driver_id  SERIAL PRIMARY KEY,
    name       VARCHAR(100) NOT NULL,
    status     VARCHAR(10) NOT NULL DEFAULT 'offline'
               CHECK (status IN ('online', 'offline', 'busy')),
    latitude   DOUBLE PRECISION NOT NULL,
    longitude  DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE vehicles (
    vehicle_id   SERIAL PRIMARY KEY,
    driver_id    INT NOT NULL REFERENCES drivers(driver_id),
    vehicle_type VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('mini', 'sedan', 'suv')),
    plate_number VARCHAR(20) NOT NULL UNIQUE
);

CREATE TABLE bookings (
    booking_id          SERIAL PRIMARY KEY,
    customer_id         INT NOT NULL REFERENCES customers(customer_id),
    pickup_address      VARCHAR(200) NOT NULL,
    pickup_lat          DOUBLE PRECISION NOT NULL,
    pickup_lng          DOUBLE PRECISION NOT NULL,
    destination_address VARCHAR(200) NOT NULL,
    dest_lat            DOUBLE PRECISION NOT NULL,
    dest_lng            DOUBLE PRECISION NOT NULL,
    vehicle_type        VARCHAR(10) NOT NULL CHECK (vehicle_type IN ('mini', 'sedan', 'suv')),
    status              VARCHAR(20) NOT NULL DEFAULT 'requested',
    created_at          TIMESTAMP NOT NULL DEFAULT NOW()
);

-- Filled in Phase 3 (one row per assignment attempt)
CREATE TABLE driver_assignments (
    assignment_id SERIAL PRIMARY KEY,
    booking_id    INT NOT NULL REFERENCES bookings(booking_id),
    driver_id     INT NOT NULL REFERENCES drivers(driver_id),
    assigned_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    response      VARCHAR(10) CHECK (response IN ('accepted', 'rejected', 'timeout'))
);

CREATE TABLE trips (
    trip_id    SERIAL PRIMARY KEY,
    booking_id INT NOT NULL UNIQUE REFERENCES bookings(booking_id),
    started_at TIMESTAMP,
    ended_at   TIMESTAMP,
    fare       NUMERIC(10, 2)
);

CREATE TABLE trip_events (
    event_id   SERIAL PRIMARY KEY,
    booking_id INT NOT NULL REFERENCES bookings(booking_id),
    event_type VARCHAR(30) NOT NULL,
    event_time TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_bookings_status ON bookings(status);
CREATE INDEX idx_events_booking  ON trip_events(booking_id);
