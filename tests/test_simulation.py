"""Trip outcomes after assignment: cancellation and completed trips."""
from app.db import get_conn, get_cursor
from scripts.simulate_trips import process_booking
from tests.helpers import add_booking, add_customer, add_driver, count_rows, force_responses
from tests.test_assignment import event_types


def _setup_one_booking():
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        driver = add_driver(cur, 18.5080, 73.8080)
        booking = add_booking(cur, customer)
        cur.execute(
            "INSERT INTO trip_events (booking_id, event_type) VALUES (%s, 'booking_created')",
            (booking["booking_id"],),
        )
    return booking["booking_id"], driver


def test_cancelled_booking_creates_no_trip_and_frees_the_driver(db, monkeypatch):
    force_responses(monkeypatch, ["accepted"])
    monkeypatch.setattr("scripts.simulate_trips.random.random", lambda: 0.0)   # 0.0 -> "cancel"
    booking_id, driver = _setup_one_booking()

    assert process_booking(booking_id) == "cancelled"

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT status FROM bookings WHERE booking_id = %s", (booking_id,))
        assert cur.fetchone()["status"] == "cancelled"
        assert count_rows(cur, "trips") == 0
        cur.execute("SELECT status FROM drivers WHERE driver_id = %s", (driver,))
        assert cur.fetchone()["status"] == "online"
        assert "booking_cancelled" in event_types(cur, booking_id)


def test_completed_trip_is_saved_with_fare_and_times(db, monkeypatch):
    force_responses(monkeypatch, ["accepted"])
    monkeypatch.setattr("scripts.simulate_trips.random.random", lambda: 0.99)  # no cancel, no bad data
    booking_id, driver = _setup_one_booking()

    assert process_booking(booking_id) == "completed"

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM trips WHERE booking_id = %s", (booking_id,))
        trip = cur.fetchone()
        assert trip["fare"] > 0
        assert trip["ended_at"] > trip["started_at"]
        cur.execute("SELECT status FROM bookings WHERE booking_id = %s", (booking_id,))
        assert cur.fetchone()["status"] == "completed"
        events = event_types(cur, booking_id)
        assert "trip_started" in events and "trip_completed" in events
