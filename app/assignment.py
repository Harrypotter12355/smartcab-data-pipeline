"""Phase 3: automatic driver assignment.

Flow for one booking:
  1. Find drivers who are ONLINE and have the right vehicle type (and lock them).
  2. Rank them: nearest first, busier drivers get a small penalty.
  3. Ask them one by one. Each answers accepted / rejected / timeout (simulated).
  4. First 'accepted' wins. If nobody accepts -> booking becomes 'unassigned'.
Every attempt is saved in driver_assignments, every step in trip_events.
"""
import math
import random

# ---- Settings you can change and experiment with ----
RESPONSE_CHOICES = ["accepted", "rejected", "timeout"]
RESPONSE_WEIGHTS = [60, 25, 15]   # chance in %: 60% accept, 25% reject, 15% timeout
DISTANCE_WEIGHT = 1.0             # score = distance_km * this ...
WORKLOAD_WEIGHT = 0.5             # ... + completed_trips * this   (lower score = better)


def haversine_km(lat1, lon1, lat2, lon2):
    """Straight-line distance in km between two lat/long points."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def log_event(cur, booking_id, event_type):
    cur.execute(
        "INSERT INTO trip_events (booking_id, event_type) VALUES (%s, %s)",
        (booking_id, event_type),
    )


def find_candidates(cur, booking):
    """Eligible drivers, best first. FOR UPDATE locks them so two bookings
    can't grab the same driver at the same time."""
    cur.execute(
        """
        SELECT d.driver_id, d.latitude, d.longitude,
               (SELECT COUNT(*) FROM driver_assignments da
                 WHERE da.driver_id = d.driver_id AND da.response = 'accepted') AS workload
        FROM drivers d
        JOIN vehicles v ON v.driver_id = d.driver_id
        WHERE d.status = 'online' AND v.vehicle_type = %s
        FOR UPDATE OF d SKIP LOCKED
        """,
        (booking["vehicle_type"],),
    )
    drivers = cur.fetchall()
    for d in drivers:
        d["distance_km"] = haversine_km(
            booking["pickup_lat"], booking["pickup_lng"], d["latitude"], d["longitude"]
        )
        d["score"] = DISTANCE_WEIGHT * d["distance_km"] + WORKLOAD_WEIGHT * d["workload"]
    drivers.sort(key=lambda d: d["score"])
    return drivers


def assign_driver(cur, booking):
    """Tries drivers one by one. Returns {"status", "driver_id", "attempts"}."""
    booking_id = booking["booking_id"]
    candidates = find_candidates(cur, booking)
    attempts = 0

    for d in candidates:
        attempts += 1
        response = random.choices(RESPONSE_CHOICES, weights=RESPONSE_WEIGHTS)[0]

        cur.execute(
            "INSERT INTO driver_assignments (booking_id, driver_id, response) VALUES (%s, %s, %s)",
            (booking_id, d["driver_id"], response),
        )

        if response == "accepted":
            cur.execute("UPDATE drivers SET status = 'busy' WHERE driver_id = %s", (d["driver_id"],))
            cur.execute("UPDATE bookings SET status = 'assigned' WHERE booking_id = %s", (booking_id,))
            log_event(cur, booking_id, "driver_assigned")
            return {"status": "assigned", "driver_id": d["driver_id"], "attempts": attempts}

        log_event(cur, booking_id, f"assignment_{response}")   # assignment_rejected / assignment_timeout

    # Nobody said yes (or no eligible driver at all) -> controlled status, no crash
    cur.execute("UPDATE bookings SET status = 'unassigned' WHERE booking_id = %s", (booking_id,))
    log_event(cur, booking_id, "no_driver_found")
    return {"status": "unassigned", "driver_id": None, "attempts": attempts}
