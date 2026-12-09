"""Phase 4 helper: makes realistic trip data so the ETL has something to process.

Run from the project root:
    python -m scripts.simulate_trips --new 200

What it does:
  1. Sets all drivers to 'online'.
  2. (optional) Creates N new bookings spread over the last 14 days.
  3. For every booking still 'requested' or 'assigned': assigns a driver (Phase 3 code),
     then simulates the outcome: completed trip (90%) or cancelled (10%).
  4. About 10% of completed trips get DELIBERATELY BAD data (missing fare or
     end time before start time) so you can watch the ETL catch them.
"""
import argparse
import random
from collections import Counter
from datetime import datetime, timedelta

from app.assignment import assign_driver, haversine_km
from app.db import get_conn, get_cursor
from scripts.generate_data import AREAS, VEHICLES, rand_point

BASE_FARE = {"mini": 40, "sedan": 60, "suv": 90}   # rupees
PER_KM = {"mini": 11, "sedan": 14, "suv": 19}      # rupees per km
CANCEL_RATE = 0.10
DIRTY_RATE = 0.10
# Busier at morning and evening rush hours (index = hour of day, 0..23)
HOUR_WEIGHTS = [1, 1, 1, 1, 1, 2, 3, 6, 9, 8, 5, 4, 5, 5, 4, 4, 5, 8, 10, 9, 6, 4, 3, 2]


def create_new_bookings(n):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT customer_id FROM customers")
        customer_ids = [r["customer_id"] for r in cur.fetchall()]
        now = datetime.now()
        for _ in range(n):
            day = now - timedelta(days=random.randint(0, 13))
            hour = random.choices(range(24), weights=HOUR_WEIGHTS)[0]
            created = day.replace(hour=hour, minute=random.randint(0, 59),
                                  second=random.randint(0, 59), microsecond=0)
            if created > now:               # don't create bookings in the future
                created -= timedelta(days=1)
            plat, plng = rand_point()
            dlat, dlng = rand_point()
            cur.execute(
                """INSERT INTO bookings (customer_id, pickup_address, pickup_lat, pickup_lng,
                       destination_address, dest_lat, dest_lng, vehicle_type, status, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'requested', %s) RETURNING booking_id""",
                (random.choice(customer_ids), random.choice(AREAS), plat, plng,
                 random.choice(AREAS), dlat, dlng, random.choice(VEHICLES), created),
            )
            booking_id = cur.fetchone()["booking_id"]
            cur.execute(
                "INSERT INTO trip_events (booking_id, event_type, event_time) "
                "VALUES (%s, 'booking_created', %s)",
                (booking_id, created),
            )
    print(f"Created {n} new bookings.")


def process_booking(booking_id):
    """Assign a driver (if needed) and simulate what happens next. Returns an outcome label."""
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM bookings WHERE booking_id = %s FOR UPDATE", (booking_id,))
        b = cur.fetchone()

        if b["status"] == "requested":
            result = assign_driver(cur, b)
            driver_id = result["driver_id"]
        else:  # already 'assigned' through the API
            cur.execute(
                "SELECT driver_id FROM driver_assignments "
                "WHERE booking_id = %s AND response = 'accepted'", (booking_id,))
            row = cur.fetchone()
            driver_id = row["driver_id"] if row else None

        # Make the timestamps of this booking's history consistent with its created_at
        created = b["created_at"]
        cur.execute(
            "UPDATE trip_events SET event_time = %s WHERE booking_id = %s "
            "AND event_type = 'booking_created'", (created, booking_id))
        cur.execute(
            "UPDATE trip_events SET event_time = %s + interval '30 seconds' "
            "WHERE booking_id = %s AND event_type <> 'booking_created'", (created, booking_id))
        cur.execute(
            "UPDATE driver_assignments SET assigned_at = %s + interval '30 seconds' "
            "WHERE booking_id = %s", (created, booking_id))

        if driver_id is None:
            return "unassigned"

        # Cancelled before the trip starts
        if random.random() < CANCEL_RATE:
            cur.execute("UPDATE bookings SET status = 'cancelled' WHERE booking_id = %s", (booking_id,))
            cur.execute(
                "INSERT INTO trip_events (booking_id, event_type, event_time) "
                "VALUES (%s, 'booking_cancelled', %s)",
                (booking_id, created + timedelta(minutes=1)))
            cur.execute("UPDATE drivers SET status = 'online' WHERE driver_id = %s", (driver_id,))
            return "cancelled"

        # Completed trip
        km = haversine_km(b["pickup_lat"], b["pickup_lng"], b["dest_lat"], b["dest_lng"])
        minutes = max(5.0, km / 25 * 60 * random.uniform(0.8, 1.3))   # ~25 km/h city speed
        started = created + timedelta(minutes=random.uniform(3, 10))
        ended = started + timedelta(minutes=minutes)
        fare = round(BASE_FARE[b["vehicle_type"]] + PER_KM[b["vehicle_type"]] * km, 2)

        outcome = "completed"
        if random.random() < DIRTY_RATE:           # sprinkle in bad data on purpose
            if random.random() < 0.5:
                fare = None
                outcome = "completed_bad_fare"
            else:
                ended = started - timedelta(minutes=5)
                outcome = "completed_bad_time"

        cur.execute(
            "INSERT INTO trips (booking_id, started_at, ended_at, fare) VALUES (%s, %s, %s, %s)",
            (booking_id, started, ended, fare))
        cur.execute(
            "INSERT INTO trip_events (booking_id, event_type, event_time) VALUES (%s, 'trip_started', %s)",
            (booking_id, started))
        cur.execute(
            "INSERT INTO trip_events (booking_id, event_type, event_time) VALUES (%s, 'trip_completed', %s)",
            (booking_id, ended))
        cur.execute("UPDATE bookings SET status = 'completed' WHERE booking_id = %s", (booking_id,))
        cur.execute(
            "UPDATE drivers SET status = 'online', latitude = %s, longitude = %s WHERE driver_id = %s",
            (b["dest_lat"], b["dest_lng"], driver_id))
        return outcome


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", type=int, default=0, help="how many NEW bookings to create first")
    args = parser.parse_args()
    random.seed()   # real randomness (generate_data fixes the seed on import)

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("UPDATE drivers SET status = 'online'")

    if args.new > 0:
        create_new_bookings(args.new)

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(
            "SELECT booking_id FROM bookings WHERE status IN ('requested', 'assigned') ORDER BY booking_id")
        ids = [r["booking_id"] for r in cur.fetchall()]

    counts = Counter(process_booking(i) for i in ids)
    print(f"Processed {len(ids)} bookings:")
    for label, n in sorted(counts.items()):
        print(f"  {label}: {n}")


if __name__ == "__main__":
    main()
