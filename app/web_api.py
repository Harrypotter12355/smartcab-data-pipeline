"""Web platform API: accounts, live ride requests (customers) and offers / trips (drivers)."""
from fastapi import APIRouter, Depends, HTTPException, Query

from app.assignment import haversine_km, log_event
from app.auth import (create_session, get_current_account, hash_password,
                      require_customer, require_driver, verify_password)
from app.db import get_conn, get_cursor
from app.dispatch import (OFFER_TIMEOUT_SECONDS, DispatchError, refresh_booking,
                          respond_to_offer, ride_view)
from app.pricing import BASE_FARE, calculate_fare
from app.web_models import (LocationRequest, LoginRequest, RegisterRequest,
                            RideRequest, StatusRequest)

router = APIRouter()
MIN_TRIP_KM = 0.2
PUNE_CENTER = (18.5204, 73.8567)


# ------------------------------------------------------------------ accounts
@router.post("/auth/register", status_code=201)
def register(r: RegisterRequest):
    username = r.username.lower()
    if r.role == "driver" and (not r.vehicle_type or not r.plate_number):
        raise HTTPException(status_code=422, detail="Drivers must give a vehicle type and plate number")

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT 1 FROM accounts WHERE username = %s", (username,))
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="Username already taken")

        if r.role == "customer":
            cur.execute("INSERT INTO customers (name, phone) VALUES (%s, %s) RETURNING customer_id",
                        (r.name, r.phone))
            ref_id = cur.fetchone()["customer_id"]
        else:
            cur.execute("SELECT 1 FROM vehicles WHERE plate_number = %s", (r.plate_number,))
            if cur.fetchone():
                raise HTTPException(status_code=409, detail="This plate number is already registered")
            cur.execute(
                "INSERT INTO drivers (name, status, latitude, longitude) VALUES (%s, 'offline', %s, %s) "
                "RETURNING driver_id", (r.name, PUNE_CENTER[0], PUNE_CENTER[1]))
            ref_id = cur.fetchone()["driver_id"]
            cur.execute("INSERT INTO vehicles (driver_id, vehicle_type, plate_number) VALUES (%s, %s, %s)",
                        (ref_id, r.vehicle_type, r.plate_number))

        cur.execute(
            "INSERT INTO accounts (role, ref_id, username, password_hash) VALUES (%s, %s, %s, %s) "
            "RETURNING account_id", (r.role, ref_id, username, hash_password(r.password)))
        token = create_session(cur, cur.fetchone()["account_id"])
    return {"token": token, "role": r.role, "name": r.name}


@router.post("/auth/login")
def login(r: LoginRequest):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM accounts WHERE username = %s", (r.username.lower(),))
        account = cur.fetchone()
        if account is None or not verify_password(r.password, account["password_hash"]):
            raise HTTPException(status_code=401, detail="Wrong username or password")
        if account["role"] == "customer":
            cur.execute("SELECT name FROM customers WHERE customer_id = %s", (account["ref_id"],))
        else:
            cur.execute("SELECT name FROM drivers WHERE driver_id = %s", (account["ref_id"],))
        name = cur.fetchone()["name"]
        token = create_session(cur, account["account_id"])
    return {"token": token, "role": account["role"], "name": name}


@router.get("/auth/me")
def me(account=Depends(get_current_account)):
    return {"role": account["role"], "username": account["username"]}


# ------------------------------------------------------------------ customer
@router.get("/rides/estimate")
def estimate(pickup_lat: float = Query(ge=-90, le=90), pickup_lng: float = Query(ge=-180, le=180),
             dest_lat: float = Query(ge=-90, le=90), dest_lng: float = Query(ge=-180, le=180)):
    km = haversine_km(pickup_lat, pickup_lng, dest_lat, dest_lng)
    return {"distance_km": round(km, 2),
            "fares": {vehicle: calculate_fare(vehicle, km) for vehicle in BASE_FARE}}


@router.post("/rides", status_code=201)
def request_ride(r: RideRequest, account=Depends(require_customer)):
    km = haversine_km(r.pickup_lat, r.pickup_lng, r.dest_lat, r.dest_lng)
    if km < MIN_TRIP_KM:
        raise HTTPException(status_code=422, detail="Pickup and destination are too close together")

    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT 1 FROM bookings WHERE customer_id = %s AND status IN ('requested', 'assigned')",
                    (account["ref_id"],))
        if cur.fetchone():
            raise HTTPException(status_code=409, detail="You already have an active ride")
        cur.execute(
            """INSERT INTO bookings (customer_id, pickup_address, pickup_lat, pickup_lng,
                   destination_address, dest_lat, dest_lng, vehicle_type, status)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'requested') RETURNING booking_id""",
            (account["ref_id"], r.pickup_address, r.pickup_lat, r.pickup_lng,
             r.destination_address, r.dest_lat, r.dest_lng, r.vehicle_type))
        booking_id = cur.fetchone()["booking_id"]
        log_event(cur, booking_id, "booking_created")
        refresh_booking(cur, booking_id)
        return ride_view(cur, booking_id)


@router.get("/rides")
def my_rides(account=Depends(require_customer)):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT booking_id FROM bookings WHERE customer_id = %s ORDER BY booking_id DESC LIMIT 20",
                    (account["ref_id"],))
        return [ride_view(cur, row["booking_id"]) for row in cur.fetchall()]


def _own_ride_or_404(cur, ride_id, customer_id):
    cur.execute("SELECT customer_id FROM bookings WHERE booking_id = %s", (ride_id,))
    row = cur.fetchone()
    if row is None or row["customer_id"] != customer_id:
        raise HTTPException(status_code=404, detail="Ride not found")


@router.get("/rides/{ride_id}")
def get_ride(ride_id: int, account=Depends(require_customer)):
    try:
        with get_conn() as conn, get_cursor(conn) as cur:
            _own_ride_or_404(cur, ride_id, account["ref_id"])
            refresh_booking(cur, ride_id)          # keeps the search moving
            return ride_view(cur, ride_id)
    except DispatchError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)


@router.post("/rides/{ride_id}/cancel")
def cancel_ride(ride_id: int, account=Depends(require_customer)):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM bookings WHERE booking_id = %s AND customer_id = %s FOR UPDATE",
                    (ride_id, account["ref_id"]))
        booking = cur.fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="Ride not found")
        searching = booking["status"] == "requested"
        waiting_for_pickup = booking["status"] == "assigned" and booking["trip_started_at"] is None
        if not (searching or waiting_for_pickup):
            raise HTTPException(status_code=409, detail="This ride can no longer be cancelled")
        if waiting_for_pickup:
            cur.execute("SELECT driver_id FROM driver_assignments WHERE booking_id = %s AND response = 'accepted'",
                        (ride_id,))
            cur.execute("UPDATE drivers SET status = 'online' WHERE driver_id = %s", (cur.fetchone()["driver_id"],))
        cur.execute("UPDATE bookings SET status = 'cancelled' WHERE booking_id = %s", (ride_id,))
        log_event(cur, ride_id, "booking_cancelled")
        return ride_view(cur, ride_id)


# ------------------------------------------------------------------- driver
@router.get("/driver/me")
def driver_me(account=Depends(require_driver)):
    driver_id = account["ref_id"]
    with get_conn() as conn, get_cursor(conn) as cur:
        # Keep rides that were offered to this driver moving (expired offers go to the next driver)
        cur.execute(
            """SELECT DISTINCT a.booking_id FROM driver_assignments a
               JOIN bookings b ON b.booking_id = a.booking_id
               WHERE a.driver_id = %s AND a.response IS NULL AND b.status = 'requested'""", (driver_id,))
        for row in cur.fetchall():
            refresh_booking(cur, row["booking_id"])

        cur.execute(
            """SELECT d.driver_id, d.name, d.status, d.latitude, d.longitude, v.vehicle_type, v.plate_number
               FROM drivers d LEFT JOIN vehicles v ON v.driver_id = d.driver_id WHERE d.driver_id = %s""",
            (driver_id,))
        driver = cur.fetchone()

        cur.execute(
            """SELECT a.assignment_id, b.booking_id, b.pickup_address, b.pickup_lat, b.pickup_lng,
                      b.destination_address, b.dest_lat, b.dest_lng, b.vehicle_type,
                      EXTRACT(EPOCH FROM (a.assigned_at::timestamptz + make_interval(secs => %s) - NOW()))
                          AS seconds_left
               FROM driver_assignments a JOIN bookings b ON b.booking_id = a.booking_id
               WHERE a.driver_id = %s AND a.response IS NULL AND b.status = 'requested'
                 AND a.assigned_at > NOW() - make_interval(secs => %s)
               ORDER BY a.assignment_id DESC LIMIT 1""",
            (OFFER_TIMEOUT_SECONDS, driver_id, OFFER_TIMEOUT_SECONDS))
        offer = cur.fetchone()
        if offer:
            trip_km = haversine_km(offer["pickup_lat"], offer["pickup_lng"], offer["dest_lat"], offer["dest_lng"])
            offer["seconds_left"] = max(0, int(float(offer["seconds_left"])))
            offer["trip_distance_km"] = round(trip_km, 2)
            offer["pickup_distance_km"] = round(
                haversine_km(driver["latitude"], driver["longitude"], offer["pickup_lat"], offer["pickup_lng"]), 2)
            offer["estimated_fare"] = calculate_fare(offer["vehicle_type"], trip_km)

        cur.execute(
            """SELECT b.booking_id, b.pickup_address, b.pickup_lat, b.pickup_lng, b.destination_address,
                      b.dest_lat, b.dest_lng, b.vehicle_type, b.trip_started_at, c.name AS customer_name
               FROM bookings b
               JOIN driver_assignments a ON a.booking_id = b.booking_id AND a.response = 'accepted'
                                        AND a.driver_id = %s
               JOIN customers c ON c.customer_id = b.customer_id
               WHERE b.status = 'assigned' ORDER BY b.booking_id DESC LIMIT 1""", (driver_id,))
        active = cur.fetchone()
        if active:
            trip_km = haversine_km(active["pickup_lat"], active["pickup_lng"], active["dest_lat"], active["dest_lng"])
            active["estimated_fare"] = calculate_fare(active["vehicle_type"], trip_km)
            active["stage"] = "on_trip" if active["trip_started_at"] else "to_pickup"

        cur.execute(
            """SELECT COUNT(*) AS trips, COALESCE(SUM(t.fare), 0) AS earnings
               FROM trips t JOIN driver_assignments a ON a.booking_id = t.booking_id AND a.response = 'accepted'
               WHERE a.driver_id = %s AND t.ended_at >= date_trunc('day', NOW())""", (driver_id,))
        stats = cur.fetchone()
        stats["earnings"] = float(stats["earnings"])
    return {"driver": driver, "offer": offer, "active_ride": active, "stats": stats}


@router.post("/driver/status")
def set_status(body: StatusRequest, account=Depends(require_driver)):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT status FROM drivers WHERE driver_id = %s FOR UPDATE", (account["ref_id"],))
        if cur.fetchone()["status"] == "busy":
            raise HTTPException(status_code=409, detail="Finish your current ride first")
        new_status = "online" if body.online else "offline"
        cur.execute("UPDATE drivers SET status = %s WHERE driver_id = %s", (new_status, account["ref_id"]))
    return {"status": new_status}


@router.post("/driver/location")
def set_location(body: LocationRequest, account=Depends(require_driver)):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("UPDATE drivers SET latitude = %s, longitude = %s WHERE driver_id = %s",
                    (body.lat, body.lng, account["ref_id"]))
    return {"ok": True}


def _answer_offer(assignment_id, accept, account):
    try:
        with get_conn() as conn, get_cursor(conn) as cur:
            result = respond_to_offer(cur, account["ref_id"], assignment_id, accept)
    except DispatchError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    if result == "expired":
        raise HTTPException(status_code=409, detail="This offer has expired")
    return {"result": result}


@router.post("/driver/offers/{assignment_id}/accept")
def accept_offer(assignment_id: int, account=Depends(require_driver)):
    return _answer_offer(assignment_id, True, account)


@router.post("/driver/offers/{assignment_id}/reject")
def reject_offer(assignment_id: int, account=Depends(require_driver)):
    return _answer_offer(assignment_id, False, account)


def _my_active_booking(cur, ride_id, driver_id):
    cur.execute(
        """SELECT b.* FROM bookings b
           JOIN driver_assignments a ON a.booking_id = b.booking_id AND a.response = 'accepted'
                                    AND a.driver_id = %s
           WHERE b.booking_id = %s AND b.status = 'assigned' FOR UPDATE OF b""",
        (driver_id, ride_id))
    booking = cur.fetchone()
    if booking is None:
        raise HTTPException(status_code=404, detail="No active ride with this id")
    return booking


@router.post("/driver/rides/{ride_id}/start")
def start_trip(ride_id: int, account=Depends(require_driver)):
    with get_conn() as conn, get_cursor(conn) as cur:
        booking = _my_active_booking(cur, ride_id, account["ref_id"])
        if booking["trip_started_at"] is not None:
            raise HTTPException(status_code=409, detail="Trip already started")
        cur.execute("UPDATE bookings SET trip_started_at = NOW() WHERE booking_id = %s", (ride_id,))
        log_event(cur, ride_id, "trip_started")
    return {"ok": True}


@router.post("/driver/rides/{ride_id}/complete")
def complete_trip(ride_id: int, account=Depends(require_driver)):
    with get_conn() as conn, get_cursor(conn) as cur:
        booking = _my_active_booking(cur, ride_id, account["ref_id"])
        if booking["trip_started_at"] is None:
            raise HTTPException(status_code=409, detail="Start the trip first")
        km = haversine_km(booking["pickup_lat"], booking["pickup_lng"], booking["dest_lat"], booking["dest_lng"])
        fare = calculate_fare(booking["vehicle_type"], km)
        # The trips row is created only now, when everything about the trip is known.
        cur.execute("INSERT INTO trips (booking_id, started_at, ended_at, fare) VALUES (%s, %s, NOW(), %s)",
                    (ride_id, booking["trip_started_at"], fare))
        cur.execute("UPDATE bookings SET status = 'completed' WHERE booking_id = %s", (ride_id,))
        cur.execute("UPDATE drivers SET status = 'online', latitude = %s, longitude = %s WHERE driver_id = %s",
                    (booking["dest_lat"], booking["dest_lng"], account["ref_id"]))
        log_event(cur, ride_id, "trip_completed")
    return {"fare": fare}
