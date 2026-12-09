"""Small functions that insert test data and make random answers predictable."""
from app.db import get_conn, get_cursor


def add_customer(cur, name="Test Customer"):
    cur.execute("INSERT INTO customers (name) VALUES (%s) RETURNING customer_id", (name,))
    return cur.fetchone()["customer_id"]


def add_driver(cur, lat=18.5080, lng=73.8080, status="online", vehicle_type="sedan", name="Test Driver"):
    cur.execute(
        "INSERT INTO drivers (name, status, latitude, longitude) VALUES (%s, %s, %s, %s) RETURNING driver_id",
        (name, status, lat, lng),
    )
    driver_id = cur.fetchone()["driver_id"]
    cur.execute(
        "INSERT INTO vehicles (driver_id, vehicle_type, plate_number) VALUES (%s, %s, %s)",
        (driver_id, vehicle_type, f"MH12-T-{driver_id}"),
    )
    return driver_id


def add_booking(cur, customer_id, vehicle_type="sedan", status="requested",
                pickup=(18.5074, 73.8077), dest=(18.5912, 73.7389)):
    cur.execute(
        """INSERT INTO bookings (customer_id, pickup_address, pickup_lat, pickup_lng,
               destination_address, dest_lat, dest_lng, vehicle_type, status)
           VALUES (%s, 'Kothrud', %s, %s, 'Hinjewadi', %s, %s, %s, %s) RETURNING *""",
        (customer_id, pickup[0], pickup[1], dest[0], dest[1], vehicle_type, status),
    )
    return cur.fetchone()


def count_rows(cur, table):
    cur.execute(f"SELECT COUNT(*) AS n FROM {table}")
    return cur.fetchone()["n"]


def fetch_all(sql, params=None):
    """Runs a SELECT in the test database and returns all rows."""
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def force_responses(monkeypatch, *responses):
    """Makes the 'random' driver answers predictable.
    force_responses(monkeypatch, "rejected", "accepted")  (a list works too)"""
    flat = []
    for r in responses:
        flat.extend(r if isinstance(r, (list, tuple)) else [r])
    answers = iter(flat)
    monkeypatch.setattr("app.assignment.random.choices", lambda *a, **k: [next(answers)])


def add_web_driver(cur, lat=18.5080, lng=73.8080, status="online", vehicle_type="sedan", name="Web Driver"):
    """A driver WITH a login account. Only these drivers are offered live (web) rides."""
    driver_id = add_driver(cur, lat, lng, status=status, vehicle_type=vehicle_type, name=name)
    cur.execute(
        "INSERT INTO accounts (role, ref_id, username, password_hash) VALUES ('driver', %s, %s, 'x')",
        (driver_id, f"driver{driver_id}"),
    )
    return driver_id


def run_sql(sql, params=None):
    """Runs an UPDATE / INSERT in the test database."""
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(sql, params)
