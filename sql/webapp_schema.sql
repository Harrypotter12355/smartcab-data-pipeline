-- Web platform additions. Safe to run many times (the API runs it automatically at startup).

-- Logins for customers and drivers (ref_id = customer_id or driver_id)
CREATE TABLE IF NOT EXISTS accounts (
    account_id    SERIAL PRIMARY KEY,
    role          VARCHAR(10) NOT NULL CHECK (role IN ('customer', 'driver')),
    ref_id        INT NOT NULL,
    username      VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(200) NOT NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- One row per logged-in browser
CREATE TABLE IF NOT EXISTS sessions (
    token      VARCHAR(100) PRIMARY KEY,
    account_id INT NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- When the driver pressed "Start trip". The trips row is only created when the trip is
-- COMPLETE, so the ETL never sees half-finished trips.
ALTER TABLE bookings ADD COLUMN IF NOT EXISTS trip_started_at TIMESTAMP;

-- A driver_assignments row with response = NULL is an offer the driver has not answered yet.
CREATE INDEX IF NOT EXISTS idx_assignments_pending ON driver_assignments(driver_id) WHERE response IS NULL;
