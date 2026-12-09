"""FastAPI app. Run: uvicorn app.main:app --reload
API docs:      http://localhost:8000/docs
Web platform:  http://localhost:8000/web/
"""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from app.assignment import assign_driver
from app.db import get_conn, get_cursor
from app.models import BookingCreate
from app.web_api import router as web_router

ROOT = Path(__file__).resolve().parents[1]


def ensure_webapp_schema():
    """Adds the web-platform tables/columns if they are missing (safe to run every time)."""
    sql = (ROOT / "sql" / "webapp_schema.sql").read_text(encoding="utf-8")
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(sql)


@asynccontextmanager
async def lifespan(app):
    ensure_webapp_schema()
    yield


app = FastAPI(title="Smart Cab Booking API", lifespan=lifespan)
app.include_router(web_router)


@app.get("/")
def health():
    return {"status": "ok"}


@app.post("/bookings", status_code=201)
def create_booking(b: BookingCreate):
    """Simulation API: drivers answer randomly (used by the data pipeline demo)."""
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT 1 FROM customers WHERE customer_id = %s", (b.customer_id,))
        if cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="Customer not found")

        cur.execute(
            """
            INSERT INTO bookings (customer_id, pickup_address, pickup_lat, pickup_lng,
                                  destination_address, dest_lat, dest_lng, vehicle_type, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'requested')
            RETURNING *
            """,
            (b.customer_id, b.pickup_address, b.pickup_lat, b.pickup_lng,
             b.destination_address, b.dest_lat, b.dest_lng, b.vehicle_type),
        )
        booking = cur.fetchone()
        log_id = booking["booking_id"]
        cur.execute(
            "INSERT INTO trip_events (booking_id, event_type) VALUES (%s, 'booking_created')",
            (log_id,),
        )

        result = assign_driver(cur, booking)

        cur.execute("SELECT * FROM bookings WHERE booking_id = %s", (log_id,))
        booking = cur.fetchone()

    return {**booking, "assigned_driver_id": result["driver_id"], "attempts": result["attempts"]}


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: int):
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT * FROM bookings WHERE booking_id = %s", (booking_id,))
        booking = cur.fetchone()
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    return booking


@app.get("/bookings/{booking_id}/assignments")
def get_assignments(booking_id: int):
    """Shows every driver that was asked for this booking, and what they answered."""
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(
            "SELECT * FROM driver_assignments WHERE booking_id = %s ORDER BY assignment_id",
            (booking_id,),
        )
        return cur.fetchall()


@app.get("/drivers")
def list_drivers(status: Optional[str] = Query(None, pattern="^(online|offline|busy)$")):
    sql = """
        SELECT d.driver_id, d.name, d.status, d.latitude, d.longitude,
               v.vehicle_type, v.plate_number
        FROM drivers d
        LEFT JOIN vehicles v ON v.driver_id = d.driver_id
    """
    params = ()
    if status:
        sql += " WHERE d.status = %s"
        params = (status,)
    sql += " ORDER BY d.driver_id"
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


# The web pages (served last so they never hide an API route)
app.mount("/web", StaticFiles(directory=ROOT / "web", html=True), name="web")
