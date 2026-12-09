"""ETL: validation rules, quarantine, reruns must not duplicate, duplicate trips are blocked."""
from datetime import datetime, timedelta

import psycopg2.errors
import pytest

from app.db import get_conn, get_cursor
from etl.etl_pipeline import run, transform, validate
from tests.helpers import add_booking, add_customer, add_driver, count_rows

T0 = datetime(2026, 10, 20, 9, 30)

BASE_ROW = dict(
    trip_id=1, booking_id=1, customer_id=1, driver_id=5, vehicle_type="sedan",
    booking_status="completed", pickup_address="Kothrud", pickup_lat=18.5074, pickup_lng=73.8077,
    destination_address="Hinjewadi", dest_lat=18.5912, dest_lng=73.7389,
    started_at=T0, ended_at=T0 + timedelta(minutes=30), fare=225.0,
)


# ---------- pure logic (no database needed) ----------
def test_clean_row_has_no_problems():
    assert validate(BASE_ROW) == []


@pytest.mark.parametrize("change, expected", [
    ({"fare": None}, "missing_fare"),
    ({"fare": -5}, "invalid_fare"),
    ({"ended_at": T0 - timedelta(minutes=5)}, "ended_before_started"),
    ({"ended_at": None}, "missing_timestamp"),
    ({"ended_at": T0 + timedelta(hours=9)}, "unrealistic_duration"),
    ({"driver_id": None}, "missing_driver"),
])
def test_validate_flags_bad_rows(change, expected):
    assert validate({**BASE_ROW, **change}) == [expected]


def test_transform_adds_duration_distance_and_time_parts():
    out = transform(BASE_ROW)
    assert out["duration_minutes"] == 30.0
    assert out["trip_hour"] == 9
    assert out["trip_date"] == T0.date()
    assert 11.0 < out["distance_km"] < 12.5


# ---------- with the test database ----------
def add_trip(cur, customer, driver, fare, started, ended):
    booking = add_booking(cur, customer, status="completed")
    cur.execute(
        "INSERT INTO driver_assignments (booking_id, driver_id, response) VALUES (%s, %s, 'accepted')",
        (booking["booking_id"], driver),
    )
    cur.execute(
        "INSERT INTO trips (booking_id, started_at, ended_at, fare) VALUES (%s, %s, %s, %s) RETURNING trip_id",
        (booking["booking_id"], started, ended, fare),
    )
    return booking["booking_id"], cur.fetchone()["trip_id"]


def seed_three_trips():
    """1 good trip, 1 with missing fare, 1 that ends before it starts."""
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        driver = add_driver(cur, 18.5080, 73.8080)
        add_trip(cur, customer, driver, 200.0, T0, T0 + timedelta(minutes=30))
        add_trip(cur, customer, driver, None, T0, T0 + timedelta(minutes=30))
        add_trip(cur, customer, driver, 150.0, T0, T0 - timedelta(minutes=5))
        return customer, driver


def counts():
    with get_conn() as conn, get_cursor(conn) as cur:
        return (count_rows(cur, "analytics_fact_trips"), count_rows(cur, "quarantine_trips"))


def test_etl_loads_good_trips_and_quarantines_bad_ones(db):
    seed_three_trips()
    run()
    assert counts() == (1, 2)
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT reasons FROM quarantine_trips")
        assert {r["reasons"] for r in cur.fetchall()} == {"missing_fare", "ended_before_started"}


def test_rerunning_etl_does_not_duplicate_anything(db):
    seed_three_trips()
    run()
    run()
    run(full_refresh=True)
    assert counts() == (1, 2)


def test_second_run_picks_up_only_new_trips(db):
    customer, driver = seed_three_trips()
    run()
    with get_conn() as conn, get_cursor(conn) as cur:
        add_trip(cur, customer, driver, 300.0, T0, T0 + timedelta(minutes=40))
    run()
    assert counts() == (2, 2)


def test_every_source_trip_is_either_clean_or_quarantined(db):
    seed_three_trips()
    run()
    with get_conn() as conn, get_cursor(conn) as cur:
        source = count_rows(cur, "trips")
    assert source == sum(counts())


def test_etl_run_is_logged(db):
    seed_three_trips()
    run()
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM etl_runs ORDER BY run_id DESC LIMIT 1")
        last = cur.fetchone()
    assert last["status"] == "success"
    assert (last["rows_extracted"], last["rows_loaded"], last["rows_quarantined"]) == (3, 1, 2)


def test_same_booking_cannot_have_two_trips(db):
    """Duplicate trip records must not inflate trip counts or revenue."""
    with get_conn() as conn, get_cursor(conn) as cur:
        customer = add_customer(cur)
        driver = add_driver(cur, 18.5080, 73.8080)
        booking_id, _ = add_trip(cur, customer, driver, 200.0, T0, T0 + timedelta(minutes=30))
    with pytest.raises(psycopg2.errors.UniqueViolation):
        with get_conn() as conn, get_cursor(conn) as cur:
            cur.execute(
                "INSERT INTO trips (booking_id, started_at, ended_at, fare) VALUES (%s, %s, %s, 200)",
                (booking_id, T0, T0 + timedelta(minutes=30)),
            )
