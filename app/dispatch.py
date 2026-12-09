"""Live dispatch for the web platform. Real drivers answer offers (nothing is simulated here).

How it works:
  * A ride request creates a booking with status 'requested' (= searching).
  * refresh_booking() offers the ride to the best eligible driver. The offer is a
    driver_assignments row with response = NULL (not answered yet).
  * The driver has OFFER_TIMEOUT_SECONDS to accept or reject. After that the offer counts as
    'timeout' and the next driver gets it. Every poll from a customer or driver moves things forward.
  * Only drivers who have a login account are offered live rides.
"""
from app.assignment import DISTANCE_WEIGHT, WORKLOAD_WEIGHT, haversine_km, log_event
from app.pricing import calculate_fare

OFFER_TIMEOUT_SECONDS = 20     # time a driver has to answer
SEARCH_WINDOW_SECONDS = 60     # how long we keep looking before giving up


class DispatchError(Exception):
    def __init__(self, status_code, message):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def find_live_candidates(cur, booking, exclude_driver_ids):
    """Eligible drivers, best first (locked so two rides cannot grab the same driver)."""
    cur.execute(
        """
        SELECT d.driver_id, d.latitude, d.longitude,
               (SELECT COUNT(*) FROM driver_assignments da
                 WHERE da.driver_id = d.driver_id AND da.response = 'accepted') AS workload
        FROM drivers d
        JOIN vehicles v ON v.driver_id = d.driver_id
        JOIN accounts acc ON acc.role = 'driver' AND acc.ref_id = d.driver_id
        WHERE d.status = 'online'
          AND v.vehicle_type = %s
          AND NOT (d.driver_id = ANY(%s::int[]))
          AND NOT EXISTS (
              SELECT 1 FROM driver_assignments p
              JOIN bookings pb ON pb.booking_id = p.booking_id
              WHERE p.driver_id = d.driver_id
                AND p.response IS NULL
                AND pb.status = 'requested'
                AND p.assigned_at > NOW() - make_interval(secs => %s))
        FOR UPDATE OF d SKIP LOCKED
        """,
        (booking["vehicle_type"], list(exclude_driver_ids), OFFER_TIMEOUT_SECONDS),
    )
    drivers = cur.fetchall()
    for d in drivers:
        d["distance_km"] = haversine_km(
            booking["pickup_lat"], booking["pickup_lng"], d["latitude"], d["longitude"]
        )
        d["score"] = DISTANCE_WEIGHT * d["distance_km"] + WORKLOAD_WEIGHT * d["workload"]
    drivers.sort(key=lambda d: d["score"])
    return drivers


def refresh_booking(cur, booking_id):
    """Moves a searching ride forward. Returns: waiting / offered / searching / unassigned / <status>."""
    cur.execute("SELECT * FROM bookings WHERE booking_id = %s FOR UPDATE", (booking_id,))
    booking = cur.fetchone()
    if booking is None:
        raise DispatchError(404, "Ride not found")
    if booking["status"] != "requested":
        return booking["status"]

    # 1. offers nobody answered in time become 'timeout'
    cur.execute(
        """UPDATE driver_assignments SET response = 'timeout'
           WHERE booking_id = %s AND response IS NULL
             AND assigned_at <= NOW() - make_interval(secs => %s)
           RETURNING assignment_id""",
        (booking_id, OFFER_TIMEOUT_SECONDS),
    )
    for _ in cur.fetchall():
        log_event(cur, booking_id, "assignment_timeout")

    # 2. still waiting for a driver to answer?
    cur.execute("SELECT driver_id, response FROM driver_assignments WHERE booking_id = %s", (booking_id,))
    rows = cur.fetchall()
    if any(r["response"] is None for r in rows):
        return "waiting"

    # 3. offer to the next best driver who was not asked yet
    asked = [r["driver_id"] for r in rows]
    candidates = find_live_candidates(cur, booking, asked)
    if candidates:
        cur.execute(
            "INSERT INTO driver_assignments (booking_id, driver_id) VALUES (%s, %s)",
            (booking_id, candidates[0]["driver_id"]),
        )
        log_event(cur, booking_id, "assignment_offered")
        return "offered"

    # 4. nobody to ask: keep searching for a while, then give up
    cur.execute(
        "SELECT created_at < NOW() - make_interval(secs => %s) AS expired FROM bookings WHERE booking_id = %s",
        (SEARCH_WINDOW_SECONDS, booking_id),
    )
    if cur.fetchone()["expired"]:
        cur.execute("UPDATE bookings SET status = 'unassigned' WHERE booking_id = %s", (booking_id,))
        log_event(cur, booking_id, "no_driver_found")
        return "unassigned"
    return "searching"


def respond_to_offer(cur, driver_id, assignment_id, accept):
    """A driver accepts or rejects an offer. Returns 'accepted', 'rejected' or 'expired'."""
    cur.execute(
        "SELECT booking_id FROM driver_assignments WHERE assignment_id = %s AND driver_id = %s",
        (assignment_id, driver_id),
    )
    found = cur.fetchone()
    if found is None:
        raise DispatchError(404, "Offer not found")
    booking_id = found["booking_id"]

    cur.execute("SELECT * FROM bookings WHERE booking_id = %s FOR UPDATE", (booking_id,))
    booking = cur.fetchone()
    cur.execute(
        """SELECT response, assigned_at <= NOW() - make_interval(secs => %s) AS expired
           FROM driver_assignments WHERE assignment_id = %s FOR UPDATE""",
        (OFFER_TIMEOUT_SECONDS, assignment_id),
    )
    offer = cur.fetchone()

    if offer["response"] is not None:
        raise DispatchError(409, "You already answered this offer")
    if booking["status"] != "requested":
        raise DispatchError(409, "This ride is no longer available")

    if offer["expired"]:
        cur.execute("UPDATE driver_assignments SET response = 'timeout' WHERE assignment_id = %s", (assignment_id,))
        log_event(cur, booking_id, "assignment_timeout")
        refresh_booking(cur, booking_id)
        return "expired"

    if accept:
        cur.execute("SELECT status FROM drivers WHERE driver_id = %s FOR UPDATE", (driver_id,))
        if cur.fetchone()["status"] != "online":
            raise DispatchError(409, "Go online before accepting rides")
        cur.execute("UPDATE driver_assignments SET response = 'accepted' WHERE assignment_id = %s", (assignment_id,))
        cur.execute("UPDATE bookings SET status = 'assigned' WHERE booking_id = %s", (booking_id,))
        cur.execute("UPDATE drivers SET status = 'busy' WHERE driver_id = %s", (driver_id,))
        log_event(cur, booking_id, "driver_assigned")
        return "accepted"

    cur.execute("UPDATE driver_assignments SET response = 'rejected' WHERE assignment_id = %s", (assignment_id,))
    log_event(cur, booking_id, "assignment_rejected")
    refresh_booking(cur, booking_id)
    return "rejected"


def _stage(row):
    status = row["status"]
    if status == "requested":
        return "searching"
    if status == "assigned":
        return "on_trip" if row["trip_started_at"] else "driver_on_the_way"
    if status == "completed":
        return "completed"
    if status == "cancelled":
        return "cancelled"
    return "no_driver"      # 'unassigned'


def ride_view(cur, booking_id):
    """Everything the customer page needs to show one ride."""
    cur.execute(
        """
        SELECT b.*, a.driver_id AS driver_id,
               d.name AS driver_name, d.latitude AS driver_lat, d.longitude AS driver_lng,
               v.vehicle_type AS driver_vehicle, v.plate_number,
               t.fare AS final_fare
        FROM bookings b
        LEFT JOIN driver_assignments a ON a.booking_id = b.booking_id AND a.response = 'accepted'
        LEFT JOIN drivers d ON d.driver_id = a.driver_id
        LEFT JOIN vehicles v ON v.driver_id = d.driver_id
        LEFT JOIN trips t ON t.booking_id = b.booking_id
        WHERE b.booking_id = %s
        """,
        (booking_id,),
    )
    r = cur.fetchone()
    if r is None:
        raise DispatchError(404, "Ride not found")
    cur.execute("SELECT COUNT(*) AS n FROM driver_assignments WHERE booking_id = %s", (booking_id,))
    attempts = cur.fetchone()["n"]

    stage = _stage(r)
    km = haversine_km(r["pickup_lat"], r["pickup_lng"], r["dest_lat"], r["dest_lng"])
    driver = None
    if r["driver_id"] is not None and stage in ("driver_on_the_way", "on_trip", "completed"):
        driver = {
            "name": r["driver_name"],
            "vehicle_type": r["driver_vehicle"],
            "plate_number": r["plate_number"],
            "latitude": r["driver_lat"],
            "longitude": r["driver_lng"],
        }
    return {
        "booking_id": r["booking_id"],
        "stage": stage,
        "status": r["status"],
        "vehicle_type": r["vehicle_type"],
        "pickup_address": r["pickup_address"],
        "pickup_lat": r["pickup_lat"],
        "pickup_lng": r["pickup_lng"],
        "destination_address": r["destination_address"],
        "dest_lat": r["dest_lat"],
        "dest_lng": r["dest_lng"],
        "created_at": r["created_at"],
        "distance_km": round(km, 2),
        "estimated_fare": calculate_fare(r["vehicle_type"], km),
        "fare": float(r["final_fare"]) if r["final_fare"] is not None else None,
        "attempts": attempts,
        "driver": driver,
    }
