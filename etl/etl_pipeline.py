"""Phase 4: ETL pipeline  (Extract -> Validate -> Transform -> Load).

Run from the project root:
    python -m etl.etl_pipeline                  # only NEW trips since the last run
    python -m etl.etl_pipeline --full-refresh   # re-read everything (result must not change!)

Rules this script follows:
  * Bad rows are QUARANTINED with a reason - never silently fixed or invented.
  * Re-running never creates duplicates (upserts + a watermark).
  * Every run is logged in the etl_runs table and in the console.
"""
import argparse
import logging

from app.assignment import haversine_km
from app.db import get_conn, get_cursor

PIPELINE = "trips_etl"
MAX_TRIP_HOURS = 8   # a trip longer than this is treated as bad data

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("etl")


# ---------------------------------------------------------------- EXTRACT
def get_watermark(cur):
    cur.execute("SELECT last_trip_id FROM etl_watermark WHERE pipeline_name = %s", (PIPELINE,))
    row = cur.fetchone()
    return row["last_trip_id"] if row else 0


def extract(cur, last_trip_id):
    cur.execute(
        """
        SELECT t.trip_id, t.booking_id, t.started_at, t.ended_at, t.fare,
               b.customer_id, b.vehicle_type, b.status AS booking_status,
               b.pickup_address, b.pickup_lat, b.pickup_lng,
               b.destination_address, b.dest_lat, b.dest_lng,
               da.driver_id
        FROM trips t
        JOIN bookings b ON b.booking_id = t.booking_id
        LEFT JOIN driver_assignments da
               ON da.booking_id = t.booking_id AND da.response = 'accepted'
        WHERE t.trip_id > %s
        ORDER BY t.trip_id
        """,
        (last_trip_id,),
    )
    return cur.fetchall()


# --------------------------------------------------------------- VALIDATE
def validate(row):
    """Returns a list of problems. Empty list = the row is clean."""
    problems = []
    if row["fare"] is None:
        problems.append("missing_fare")
    elif row["fare"] <= 0:
        problems.append("invalid_fare")

    if row["started_at"] is None or row["ended_at"] is None:
        problems.append("missing_timestamp")
    else:
        seconds = (row["ended_at"] - row["started_at"]).total_seconds()
        if seconds <= 0:
            problems.append("ended_before_started")
        elif seconds > MAX_TRIP_HOURS * 3600:
            problems.append("unrealistic_duration")

    if row["driver_id"] is None:
        problems.append("missing_driver")
    return problems


# -------------------------------------------------------------- TRANSFORM
def transform(row):
    """Turns a clean source row into an analytics row."""
    duration = (row["ended_at"] - row["started_at"]).total_seconds() / 60
    km = haversine_km(row["pickup_lat"], row["pickup_lng"], row["dest_lat"], row["dest_lng"])
    return {
        "trip_id": row["trip_id"],
        "booking_id": row["booking_id"],
        "customer_id": row["customer_id"],
        "driver_id": row["driver_id"],
        "vehicle_type": row["vehicle_type"],
        "pickup_address": row["pickup_address"],
        "destination_address": row["destination_address"],
        "distance_km": round(km, 2),
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "duration_minutes": round(duration, 2),
        "fare": row["fare"],
        "booking_status": row["booking_status"],
        "trip_date": row["started_at"].date(),
        "trip_hour": row["started_at"].hour,
    }


# ------------------------------------------------------------------- LOAD
UPSERT_FACT = """
INSERT INTO analytics_fact_trips
    (trip_id, booking_id, customer_id, driver_id, vehicle_type, pickup_address,
     destination_address, distance_km, started_at, ended_at, duration_minutes,
     fare, booking_status, trip_date, trip_hour)
VALUES
    (%(trip_id)s, %(booking_id)s, %(customer_id)s, %(driver_id)s, %(vehicle_type)s,
     %(pickup_address)s, %(destination_address)s, %(distance_km)s, %(started_at)s,
     %(ended_at)s, %(duration_minutes)s, %(fare)s, %(booking_status)s,
     %(trip_date)s, %(trip_hour)s)
ON CONFLICT (trip_id) DO UPDATE SET
    driver_id = EXCLUDED.driver_id,
    distance_km = EXCLUDED.distance_km,
    started_at = EXCLUDED.started_at,
    ended_at = EXCLUDED.ended_at,
    duration_minutes = EXCLUDED.duration_minutes,
    fare = EXCLUDED.fare,
    booking_status = EXCLUDED.booking_status,
    trip_date = EXCLUDED.trip_date,
    trip_hour = EXCLUDED.trip_hour,
    loaded_at = NOW()
"""

INSERT_QUARANTINE = """
INSERT INTO quarantine_trips (trip_id, booking_id, reasons, raw_fare, raw_started_at, raw_ended_at)
VALUES (%s, %s, %s, %s, %s, %s)
ON CONFLICT (trip_id) DO NOTHING
"""


def load(cur, good_rows, bad_rows):
    for r in good_rows:
        cur.execute(UPSERT_FACT, r)
    for row, problems in bad_rows:
        cur.execute(
            INSERT_QUARANTINE,
            (row["trip_id"], row["booking_id"], ", ".join(problems),
             row["fare"], row["started_at"], row["ended_at"]),
        )


def set_watermark(cur, last_trip_id):
    cur.execute(
        """
        INSERT INTO etl_watermark (pipeline_name, last_trip_id) VALUES (%s, %s)
        ON CONFLICT (pipeline_name) DO UPDATE SET last_trip_id = EXCLUDED.last_trip_id, updated_at = NOW()
        """,
        (PIPELINE, last_trip_id),
    )


def reconcile(cur):
    """Every source trip must be either in the fact table or in quarantine."""
    cur.execute("SELECT COUNT(*) AS n FROM trips")
    source = cur.fetchone()["n"]
    cur.execute("SELECT COUNT(*) AS n FROM analytics_fact_trips")
    fact = cur.fetchone()["n"]
    cur.execute("SELECT COUNT(*) AS n FROM quarantine_trips")
    quarantine = cur.fetchone()["n"]
    if source == fact + quarantine:
        log.info("Reconciliation OK: %s source trips = %s clean + %s quarantined", source, fact, quarantine)
    else:
        log.warning("Reconciliation MISMATCH: %s source trips vs %s clean + %s quarantined",
                    source, fact, quarantine)


# --------------------------------------------------------------- RUN LOG
def start_run():
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("INSERT INTO etl_runs DEFAULT VALUES RETURNING run_id")
        return cur.fetchone()["run_id"]


def finish_run(run_id, status, extracted=0, loaded=0, quarantined=0, error=None):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(
            """UPDATE etl_runs SET finished_at = NOW(), status = %s, rows_extracted = %s,
                      rows_loaded = %s, rows_quarantined = %s, error_message = %s
               WHERE run_id = %s""",
            (status, extracted, loaded, quarantined, error, run_id),
        )


# ------------------------------------------------------------------- MAIN
def run(full_refresh=False):
    run_id = start_run()
    log.info("ETL run %s started (full_refresh=%s)", run_id, full_refresh)
    try:
        with get_conn() as conn, get_cursor(conn) as cur:
            last_id = 0 if full_refresh else get_watermark(cur)
            rows = extract(cur, last_id)
            log.info("Extracted %s trips with trip_id > %s", len(rows), last_id)

            good, bad = [], []
            for row in rows:
                problems = validate(row)
                if problems:
                    bad.append((row, problems))
                    log.warning("Quarantined trip %s: %s", row["trip_id"], ", ".join(problems))
                else:
                    good.append(transform(row))

            load(cur, good, bad)
            if rows:
                set_watermark(cur, max(r["trip_id"] for r in rows))
            reconcile(cur)

        finish_run(run_id, "success", len(rows), len(good), len(bad))
        log.info("ETL run %s finished: %s loaded, %s quarantined", run_id, len(good), len(bad))
    except Exception as exc:
        log.exception("ETL run %s FAILED", run_id)
        finish_run(run_id, "failed", error=str(exc))
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--full-refresh", action="store_true", help="re-process all trips")
    run(full_refresh=parser.parse_args().full_refresh)
