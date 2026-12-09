-- Phase 4: tables used by the ETL pipeline.
-- Safe to run more than once (it never deletes anything).

-- Remembers how far the ETL has already read (so reruns only take NEW trips)
CREATE TABLE IF NOT EXISTS etl_watermark (
    pipeline_name VARCHAR(50) PRIMARY KEY,
    last_trip_id  INT NOT NULL DEFAULT 0,
    updated_at    TIMESTAMP NOT NULL DEFAULT NOW()
);

-- One row per ETL run (a diary of what the pipeline did)
CREATE TABLE IF NOT EXISTS etl_runs (
    run_id           SERIAL PRIMARY KEY,
    started_at       TIMESTAMP NOT NULL DEFAULT NOW(),
    finished_at      TIMESTAMP,
    status           VARCHAR(10) NOT NULL DEFAULT 'running',
    rows_extracted   INT DEFAULT 0,
    rows_loaded      INT DEFAULT 0,
    rows_quarantined INT DEFAULT 0,
    error_message    TEXT
);

-- CLEAN data, ready for reports and Power BI
CREATE TABLE IF NOT EXISTS analytics_fact_trips (
    trip_id             INT PRIMARY KEY,
    booking_id          INT NOT NULL,
    customer_id         INT NOT NULL,
    driver_id           INT NOT NULL,
    vehicle_type        VARCHAR(10),
    pickup_address      VARCHAR(200),
    destination_address VARCHAR(200),
    distance_km         NUMERIC(8, 2),
    started_at          TIMESTAMP NOT NULL,
    ended_at            TIMESTAMP NOT NULL,
    duration_minutes    NUMERIC(8, 2),
    fare                NUMERIC(10, 2) NOT NULL,
    booking_status      VARCHAR(20),
    trip_date           DATE,
    trip_hour           SMALLINT,
    loaded_at           TIMESTAMP NOT NULL DEFAULT NOW()
);

-- BAD data goes here instead of being silently fixed
CREATE TABLE IF NOT EXISTS quarantine_trips (
    id             SERIAL PRIMARY KEY,
    trip_id        INT NOT NULL UNIQUE,
    booking_id     INT,
    reasons        TEXT NOT NULL,
    raw_fare       NUMERIC(10, 2),
    raw_started_at TIMESTAMP,
    raw_ended_at   TIMESTAMP,
    quarantined_at TIMESTAMP NOT NULL DEFAULT NOW()
);
