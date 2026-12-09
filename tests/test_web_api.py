"""The web platform API as the browser uses it: accounts, ride requests, driver offers, trips."""
import pytest
from fastapi.testclient import TestClient

from app.main import app as fastapi_app
from etl.etl_pipeline import run as run_etl
from tests.helpers import fetch_all

RIDE = {
    "pickup_address": "Kothrud", "pickup_lat": 18.5074, "pickup_lng": 73.8077,
    "destination_address": "Hinjewadi", "dest_lat": 18.5912, "dest_lng": 73.7389,
    "vehicle_type": "sedan",
}


@pytest.fixture
def client(db):
    return TestClient(fastapi_app)


def register(client, role, username, **extra):
    body = {"role": role, "name": username.title(), "username": username, "password": "secret123", **extra}
    response = client.post("/auth/register", json=body)
    assert response.status_code == 201, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def make_driver(client, username="driver1", lat=18.508, lng=73.808):
    headers = register(client, "driver", username, vehicle_type="sedan", plate_number=f"MH12-{username}")
    assert client.post("/driver/location", json={"lat": lat, "lng": lng}, headers=headers).status_code == 200
    assert client.post("/driver/status", json={"online": True}, headers=headers).status_code == 200
    return headers


def request_ride(client, customer, **changes):
    return client.post("/rides", json={**RIDE, **changes}, headers=customer)


def offer_of(client, driver):
    return client.get("/driver/me", headers=driver).json()["offer"]


def accept(client, driver):
    offer = offer_of(client, driver)
    response = client.post(f"/driver/offers/{offer['assignment_id']}/accept", headers=driver)
    assert response.status_code == 200, response.text
    return offer["booking_id"]


# ------------------------------------------------------------ pages and accounts
def test_web_pages_are_served(client):
    for page in ["/web/", "/web/customer.html", "/web/driver.html"]:
        response = client.get(page)
        assert response.status_code == 200 and "Smart Cab" in response.text


def test_register_then_login(client):
    register(client, "customer", "anna")
    response = client.post("/auth/login", json={"username": "ANNA", "password": "secret123"})
    assert response.status_code == 200
    assert response.json()["role"] == "customer" and response.json()["name"] == "Anna"


def test_wrong_password_is_refused(client):
    register(client, "customer", "anna")
    assert client.post("/auth/login", json={"username": "anna", "password": "nope-nope"}).status_code == 401


def test_username_must_be_unique(client):
    register(client, "customer", "anna")
    response = client.post("/auth/register", json={"role": "customer", "name": "Other Anna",
                                                   "username": "anna", "password": "secret123"})
    assert response.status_code == 409


def test_driver_must_give_vehicle_details(client):
    response = client.post("/auth/register", json={"role": "driver", "name": "No Car",
                                                   "username": "nocar", "password": "secret123"})
    assert response.status_code == 422


def test_login_is_required_and_roles_are_separated(client):
    customer = register(client, "customer", "anna")
    driver = register(client, "driver", "dave", vehicle_type="mini", plate_number="MH12-DAVE")
    assert client.get("/rides").status_code == 401
    assert client.get("/driver/me", headers=customer).status_code == 403
    assert client.get("/rides", headers=driver).status_code == 403


# ------------------------------------------------------------------ ride flow
def test_estimate_gives_distance_and_fares(client):
    response = client.get("/rides/estimate", params={"pickup_lat": 18.5074, "pickup_lng": 73.8077,
                                                     "dest_lat": 18.5912, "dest_lng": 73.7389})
    body = response.json()
    assert 11 < body["distance_km"] < 12.5
    assert set(body["fares"]) == {"mini", "sedan", "suv"} and body["fares"]["suv"] > body["fares"]["mini"]


def test_full_ride_from_request_to_etl(client):
    driver = make_driver(client)
    customer = register(client, "customer", "cust1")

    ride = request_ride(client, customer).json()
    assert ride["stage"] == "searching"                       # offered, waiting for the driver
    ride_id = ride["booking_id"]

    assert accept(client, driver) == ride_id
    ride = client.get(f"/rides/{ride_id}", headers=customer).json()
    assert ride["stage"] == "driver_on_the_way" and ride["driver"]["name"] == "Driver1"

    assert client.post(f"/driver/rides/{ride_id}/start", headers=driver).status_code == 200
    assert client.get(f"/rides/{ride_id}", headers=customer).json()["stage"] == "on_trip"

    done = client.post(f"/driver/rides/{ride_id}/complete", headers=driver)
    assert done.status_code == 200 and done.json()["fare"] > 0

    ride = client.get(f"/rides/{ride_id}", headers=customer).json()
    assert ride["stage"] == "completed" and ride["fare"] > 0

    me = client.get("/driver/me", headers=driver).json()
    assert me["driver"]["status"] == "online" and me["active_ride"] is None
    assert me["stats"]["trips"] == 1 and me["stats"]["earnings"] > 0

    # the trip written by the web platform flows through the same ETL as everything else
    assert len(fetch_all("SELECT * FROM trips")) == 1
    run_etl()
    assert fetch_all("SELECT COUNT(*) AS n FROM analytics_fact_trips")[0]["n"] == 1
    assert fetch_all("SELECT COUNT(*) AS n FROM quarantine_trips")[0]["n"] == 0


def test_ride_without_drivers_keeps_searching(client):
    customer = register(client, "customer", "cust1")
    ride = request_ride(client, customer).json()
    assert ride["stage"] == "searching" and ride["attempts"] == 0
    assert client.get(f"/rides/{ride['booking_id']}", headers=customer).json()["stage"] == "searching"


def test_only_one_active_ride_at_a_time(client):
    customer = register(client, "customer", "cust1")
    assert request_ride(client, customer).status_code == 201
    assert request_ride(client, customer).status_code == 409


def test_pickup_and_destination_cannot_be_the_same_place(client):
    customer = register(client, "customer", "cust1")
    response = request_ride(client, customer, dest_lat=RIDE["pickup_lat"], dest_lng=RIDE["pickup_lng"])
    assert response.status_code == 422


def test_rejection_sends_the_offer_to_the_next_driver(client):
    nearest = make_driver(client, "near", 18.508, 73.808)
    next_best = make_driver(client, "next", 18.52, 73.82)
    customer = register(client, "customer", "cust1")
    request_ride(client, customer)

    offer = offer_of(client, nearest)
    assert offer is not None and offer_of(client, next_best) is None
    assert client.post(f"/driver/offers/{offer['assignment_id']}/reject", headers=nearest).status_code == 200

    assert offer_of(client, nearest) is None
    assert offer_of(client, next_best)["booking_id"] == offer["booking_id"]


def test_cancelling_frees_the_driver(client):
    driver = make_driver(client)
    customer = register(client, "customer", "cust1")
    ride_id = request_ride(client, customer).json()["booking_id"]
    accept(client, driver)
    assert client.get("/driver/me", headers=driver).json()["driver"]["status"] == "busy"

    response = client.post(f"/rides/{ride_id}/cancel", headers=customer)
    assert response.status_code == 200 and response.json()["stage"] == "cancelled"
    assert client.get("/driver/me", headers=driver).json()["driver"]["status"] == "online"


def test_trip_cannot_be_completed_before_it_starts(client):
    driver = make_driver(client)
    customer = register(client, "customer", "cust1")
    ride_id = request_ride(client, customer).json()["booking_id"]
    accept(client, driver)
    assert client.post(f"/driver/rides/{ride_id}/complete", headers=driver).status_code == 409


def test_busy_driver_cannot_go_offline(client):
    driver = make_driver(client)
    customer = register(client, "customer", "cust1")
    request_ride(client, customer)
    accept(client, driver)
    assert client.post("/driver/status", json={"online": False}, headers=driver).status_code == 409


def test_customers_cannot_see_each_others_rides(client):
    first = register(client, "customer", "cust1")
    second = register(client, "customer", "cust2")
    ride_id = request_ride(client, first).json()["booking_id"]
    assert client.get(f"/rides/{ride_id}", headers=second).status_code == 404
    assert client.post(f"/rides/{ride_id}/cancel", headers=second).status_code == 404
