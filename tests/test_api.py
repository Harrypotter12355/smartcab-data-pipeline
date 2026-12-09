"""Booking API: Phase 2 behaviour (plus assignment through the API)."""
import pytest
from fastapi.testclient import TestClient

from app.db import get_conn, get_cursor
from app.main import app as fastapi_app
from tests.helpers import add_customer, add_driver, fetch_all, force_responses


@pytest.fixture
def client(db):
    return TestClient(fastapi_app)


def make_customer():
    with get_conn() as conn, get_cursor(conn) as cur:
        return add_customer(cur)


def payload(customer_id, **changes):
    data = {
        "customer_id": customer_id,
        "pickup_address": "Kothrud", "pickup_lat": 18.5074, "pickup_lng": 73.8077,
        "destination_address": "Hinjewadi", "dest_lat": 18.5912, "dest_lng": 73.7389,
        "vehicle_type": "sedan",
    }
    data.update(changes)
    return data


def test_health(client):
    assert client.get("/").json() == {"status": "ok"}


def test_create_booking_assigns_a_driver_and_can_be_read_back(client, monkeypatch):
    force_responses(monkeypatch, "accepted")
    customer = make_customer()
    with get_conn() as conn, get_cursor(conn) as cur:
        driver = add_driver(cur, lat=18.508, lng=73.808)

    response = client.post("/bookings", json=payload(customer))

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "assigned" and body["assigned_driver_id"] == driver and body["attempts"] == 1

    fetched = client.get(f"/bookings/{body['booking_id']}")
    assert fetched.status_code == 200 and fetched.json()["status"] == "assigned"
    events = {r["event_type"] for r in fetch_all("SELECT event_type FROM trip_events")}
    assert {"booking_created", "driver_assigned"} <= events


def test_booking_with_no_driver_is_unassigned_not_an_error(client):
    response = client.post("/bookings", json=payload(make_customer()))
    assert response.status_code == 201
    assert response.json()["status"] == "unassigned"


def test_assignment_attempts_endpoint_shows_rejections(client, monkeypatch):
    force_responses(monkeypatch, "rejected", "accepted")
    customer = make_customer()
    with get_conn() as conn, get_cursor(conn) as cur:
        add_driver(cur, lat=18.508, lng=73.808)
        add_driver(cur, lat=18.52, lng=73.82)

    booking_id = client.post("/bookings", json=payload(customer)).json()["booking_id"]
    attempts = client.get(f"/bookings/{booking_id}/assignments").json()

    assert [a["response"] for a in attempts] == ["rejected", "accepted"]


@pytest.mark.parametrize("changes", [
    {"vehicle_type": "helicopter"},
    {"pickup_lat": 95},
    {"dest_lng": 200},
    {"pickup_address": ""},
])
def test_invalid_booking_is_rejected(client, changes):
    response = client.post("/bookings", json=payload(make_customer(), **changes))
    assert response.status_code == 422


def test_unknown_customer_gives_404(client):
    assert client.post("/bookings", json=payload(9999)).status_code == 404


def test_unknown_booking_gives_404(client):
    assert client.get("/bookings/9999").status_code == 404


def test_drivers_can_be_filtered_by_status(client):
    with get_conn() as conn, get_cursor(conn) as cur:
        add_driver(cur, status="online")
        add_driver(cur, status="offline")

    assert len(client.get("/drivers").json()) == 2
    online = client.get("/drivers", params={"status": "online"}).json()
    assert len(online) == 1 and online[0]["status"] == "online"
