"""Live dispatch: offers, accept / reject, expiry, searching and giving up."""
import pytest

from app.db import get_conn, get_cursor
from app.dispatch import DispatchError, refresh_booking, respond_to_offer
from tests.helpers import add_booking, add_customer, add_driver, add_web_driver, fetch_all, run_sql

NEAR = (18.5080, 73.8080)    # about 100 m from the pickup point
MID = (18.5200, 73.8200)     # about 2 km
FAR = (18.6000, 73.9000)     # about 14 km


def offers(booking_id):
    rows = fetch_all(
        "SELECT driver_id, response FROM driver_assignments WHERE booking_id = %s ORDER BY assignment_id",
        (booking_id,))
    return [(r["driver_id"], r["response"]) for r in rows]


def assignment_id(booking_id, driver_id):
    return fetch_all("SELECT assignment_id FROM driver_assignments WHERE booking_id = %s AND driver_id = %s",
                     (booking_id, driver_id))[0]["assignment_id"]


def status_of(table, id_column, row_id):
    return fetch_all(f"SELECT status FROM {table} WHERE {id_column} = %s", (row_id,))[0]["status"]


def events(booking_id):
    rows = fetch_all("SELECT event_type FROM trip_events WHERE booking_id = %s ORDER BY event_id", (booking_id,))
    return [r["event_type"] for r in rows]


def two_drivers_and_a_booking():
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        mid = add_web_driver(cur, *MID)
        far = add_web_driver(cur, *FAR)
        booking = add_booking(cur, customer)
    return booking["booking_id"], mid, far


def offer_to_first_driver(booking_id):
    with get_conn() as conn, get_cursor(conn) as cur:
        assert refresh_booking(cur, booking_id) == "offered"


def test_offer_goes_to_nearest_driver_that_has_an_account(db):
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        add_driver(cur, *NEAR)                      # simulated driver, no login: never offered live rides
        mid = add_web_driver(cur, *MID)
        add_web_driver(cur, *FAR)
        booking = add_booking(cur, customer)
        assert refresh_booking(cur, booking["booking_id"]) == "offered"
    assert offers(booking["booking_id"]) == [(mid, None)]
    assert events(booking["booking_id"]) == ["assignment_offered"]


def test_accepting_assigns_the_ride_and_busies_the_driver(db):
    booking_id, mid, far = two_drivers_and_a_booking()
    offer_to_first_driver(booking_id)

    with get_conn() as conn, get_cursor(conn) as cur:
        assert respond_to_offer(cur, mid, assignment_id(booking_id, mid), True) == "accepted"

    assert status_of("bookings", "booking_id", booking_id) == "assigned"
    assert status_of("drivers", "driver_id", mid) == "busy"
    assert offers(booking_id) == [(mid, "accepted")]
    assert events(booking_id) == ["assignment_offered", "driver_assigned"]


def test_rejecting_offers_the_ride_to_the_next_driver(db):
    booking_id, mid, far = two_drivers_and_a_booking()
    offer_to_first_driver(booking_id)

    with get_conn() as conn, get_cursor(conn) as cur:
        assert respond_to_offer(cur, mid, assignment_id(booking_id, mid), False) == "rejected"

    assert offers(booking_id) == [(mid, "rejected"), (far, None)]
    assert status_of("drivers", "driver_id", mid) == "online"


def test_unanswered_offer_expires_and_moves_on(db):
    booking_id, mid, far = two_drivers_and_a_booking()
    offer_to_first_driver(booking_id)
    run_sql("UPDATE driver_assignments SET assigned_at = NOW() - interval '1 minute' WHERE booking_id = %s",
            (booking_id,))

    with get_conn() as conn, get_cursor(conn) as cur:
        assert refresh_booking(cur, booking_id) == "offered"

    assert offers(booking_id) == [(mid, "timeout"), (far, None)]
    assert "assignment_timeout" in events(booking_id)


def test_answering_after_the_offer_expired_is_refused(db):
    booking_id, mid, far = two_drivers_and_a_booking()
    offer_to_first_driver(booking_id)
    aid = assignment_id(booking_id, mid)
    run_sql("UPDATE driver_assignments SET assigned_at = NOW() - interval '1 minute' WHERE booking_id = %s",
            (booking_id,))

    with get_conn() as conn, get_cursor(conn) as cur:
        assert respond_to_offer(cur, mid, aid, True) == "expired"

    assert offers(booking_id) == [(mid, "timeout"), (far, None)]
    assert status_of("bookings", "booking_id", booking_id) == "requested"


def test_no_driver_keeps_searching_then_gives_up(db):
    with get_conn() as conn, get_cursor(conn) as cur:
        booking = add_booking(cur, add_customer(cur))
        assert refresh_booking(cur, booking["booking_id"]) == "searching"
    assert status_of("bookings", "booking_id", booking["booking_id"]) == "requested"

    run_sql("UPDATE bookings SET created_at = NOW() - interval '5 minutes' WHERE booking_id = %s",
            (booking["booking_id"],))
    with get_conn() as conn, get_cursor(conn) as cur:
        assert refresh_booking(cur, booking["booking_id"]) == "unassigned"

    assert status_of("bookings", "booking_id", booking["booking_id"]) == "unassigned"
    assert events(booking["booking_id"]) == ["no_driver_found"]


def test_a_driver_with_an_open_offer_is_not_offered_a_second_ride(db):
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        add_web_driver(cur, *NEAR)
        first = add_booking(cur, customer)
        second = add_booking(cur, customer)
        assert refresh_booking(cur, first["booking_id"]) == "offered"
        assert refresh_booking(cur, second["booking_id"]) == "searching"
    assert offers(second["booking_id"]) == []


def test_a_driver_who_rejected_is_not_asked_again(db):
    with get_conn() as conn, get_cursor(conn) as cur:
        add_web_driver(cur, *NEAR)
        booking = add_booking(cur, add_customer(cur))
    booking_id = booking["booking_id"]
    offer_to_first_driver(booking_id)
    driver_id = offers(booking_id)[0][0]

    with get_conn() as conn, get_cursor(conn) as cur:
        assert respond_to_offer(cur, driver_id, assignment_id(booking_id, driver_id), False) == "rejected"
        assert refresh_booking(cur, booking_id) == "searching"

    assert offers(booking_id) == [(driver_id, "rejected")]


def test_a_driver_cannot_answer_someone_elses_offer(db):
    booking_id, mid, far = two_drivers_and_a_booking()
    offer_to_first_driver(booking_id)
    aid = assignment_id(booking_id, mid)

    with pytest.raises(DispatchError) as error:
        with get_conn() as conn, get_cursor(conn) as cur:
            respond_to_offer(cur, far, aid, True)
    assert error.value.status_code == 404
