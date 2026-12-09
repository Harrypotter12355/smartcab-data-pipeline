"""Driver assignment: who gets asked, what happens on reject / timeout / nobody available."""
from app.assignment import assign_driver, haversine_km
from app.db import get_conn, get_cursor
from tests.helpers import add_booking, add_customer, add_driver, force_responses

NEAR = (18.5080, 73.8080)    # about 100 m from the pickup point
FAR = (18.6000, 73.9000)     # about 14 km away


def asked_drivers(cur, booking_id):
    cur.execute(
        "SELECT driver_id, response FROM driver_assignments WHERE booking_id = %s ORDER BY assignment_id",
        (booking_id,),
    )
    return cur.fetchall()


def event_types(cur, booking_id):
    cur.execute("SELECT event_type FROM trip_events WHERE booking_id = %s ORDER BY event_id", (booking_id,))
    return [r["event_type"] for r in cur.fetchall()]


def test_haversine_known_distance():
    assert haversine_km(18.5074, 73.8077, 18.5074, 73.8077) == 0
    assert 11.0 < haversine_km(18.5074, 73.8077, 18.5912, 73.7389) < 12.5   # Kothrud -> Hinjewadi


def test_nearest_eligible_driver_is_chosen(db, monkeypatch):
    force_responses(monkeypatch, ["accepted"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        near = add_driver(cur, *NEAR)
        add_driver(cur, *FAR)
        booking = add_booking(cur, customer)

        result = assign_driver(cur, booking)

        assert result == {"status": "assigned", "driver_id": near, "attempts": 1}
        cur.execute("SELECT status FROM bookings WHERE booking_id = %s", (booking["booking_id"],))
        assert cur.fetchone()["status"] == "assigned"
        cur.execute("SELECT status FROM drivers WHERE driver_id = %s", (near,))
        assert cur.fetchone()["status"] == "busy"


def test_offline_busy_and_wrong_vehicle_drivers_are_never_asked(db, monkeypatch):
    force_responses(monkeypatch, ["rejected", "rejected"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        near = add_driver(cur, *NEAR)
        far = add_driver(cur, *FAR)
        add_driver(cur, *NEAR, status="offline")
        add_driver(cur, *NEAR, status="busy")
        add_driver(cur, *NEAR, vehicle_type="suv")
        booking = add_booking(cur, customer, vehicle_type="sedan")

        assign_driver(cur, booking)

        asked = [row["driver_id"] for row in asked_drivers(cur, booking["booking_id"])]
        assert asked == [near, far]     # only the 2 eligible drivers, nearest first


def test_rejection_is_recorded_and_next_driver_is_tried(db, monkeypatch):
    force_responses(monkeypatch, ["rejected", "accepted"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        near = add_driver(cur, *NEAR)
        far = add_driver(cur, *FAR)
        booking = add_booking(cur, customer)

        result = assign_driver(cur, booking)

        assert result == {"status": "assigned", "driver_id": far, "attempts": 2}
        rows = asked_drivers(cur, booking["booking_id"])
        assert [(r["driver_id"], r["response"]) for r in rows] == [(near, "rejected"), (far, "accepted")]
        assert event_types(cur, booking["booking_id"]) == ["assignment_rejected", "driver_assigned"]
        cur.execute("SELECT status FROM drivers WHERE driver_id = %s", (near,))
        assert cur.fetchone()["status"] == "online"      # the driver who said no stays available


def test_timeout_is_recorded_and_next_driver_is_tried(db, monkeypatch):
    force_responses(monkeypatch, ["timeout", "accepted"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        near = add_driver(cur, *NEAR)
        far = add_driver(cur, *FAR)
        booking = add_booking(cur, customer)

        result = assign_driver(cur, booking)

        assert result["driver_id"] == far
        rows = asked_drivers(cur, booking["booking_id"])
        assert rows[0]["driver_id"] == near and rows[0]["response"] == "timeout"
        assert event_types(cur, booking["booking_id"])[0] == "assignment_timeout"


def test_everyone_rejects_gives_unassigned_not_a_crash(db, monkeypatch):
    force_responses(monkeypatch, ["rejected", "timeout"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        add_driver(cur, *NEAR)
        add_driver(cur, *FAR)
        booking = add_booking(cur, customer)

        result = assign_driver(cur, booking)

        assert result == {"status": "unassigned", "driver_id": None, "attempts": 2}
        cur.execute("SELECT status FROM bookings WHERE booking_id = %s", (booking["booking_id"],))
        assert cur.fetchone()["status"] == "unassigned"
        assert event_types(cur, booking["booking_id"])[-1] == "no_driver_found"


def test_no_drivers_at_all_gives_unassigned(db):
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        booking = add_booking(cur, customer)

        result = assign_driver(cur, booking)

        assert result == {"status": "unassigned", "driver_id": None, "attempts": 0}
        assert event_types(cur, booking["booking_id"]) == ["no_driver_found"]


def test_two_bookings_cannot_claim_the_same_driver(db, monkeypatch):
    force_responses(monkeypatch, ["accepted", "accepted"])
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        driver = add_driver(cur, *NEAR)
        first = add_booking(cur, customer)
        second = add_booking(cur, customer)

    with get_conn() as conn, get_cursor(conn) as cur:
        assert assign_driver(cur, first)["driver_id"] == driver
    with get_conn() as conn, get_cursor(conn) as cur:
        assert assign_driver(cur, second) == {"status": "unassigned", "driver_id": None, "attempts": 0}
