"""Fills the database with fake Pune data. Run from project root: python -m scripts.generate_data"""
import random

from app.db import get_conn, get_cursor

random.seed(42)  # same data every run; remove for fully random

# Rough Pune bounding box
LAT_RANGE = (18.45, 18.62)
LNG_RANGE = (73.75, 73.95)

AREAS = ["Kothrud", "Hinjewadi", "Baner", "Wakad", "Viman Nagar", "Hadapsar",
         "Shivajinagar", "Aundh", "Kharadi", "Swargate", "Pimpri", "Camp"]
FIRST = ["Aarav", "Vivaan", "Aditya", "Rohan", "Sneha", "Priya", "Neha", "Omkar",
         "Saurabh", "Pooja", "Kunal", "Isha", "Tejas", "Riya", "Amit", "Sakshi"]
LAST = ["Patil", "Deshmukh", "Joshi", "Kulkarni", "Shinde", "Pawar", "More", "Jadhav"]
VEHICLES = ["mini", "sedan", "suv"]

N_CUSTOMERS, N_DRIVERS, N_BOOKINGS = 50, 20, 30


def rand_name():
    return f"{random.choice(FIRST)} {random.choice(LAST)}"


def rand_point():
    return round(random.uniform(*LAT_RANGE), 6), round(random.uniform(*LNG_RANGE), 6)


def main():
    with get_conn() as conn, get_cursor(conn) as cur:
        # Customers
        for _ in range(N_CUSTOMERS):
            cur.execute(
                "INSERT INTO customers (name, phone) VALUES (%s, %s)",
                (rand_name(), f"9{random.randint(100000000, 999999999)}"),
            )

        # Drivers + vehicles
        for i in range(N_DRIVERS):
            lat, lng = rand_point()
            status = random.choices(["online", "offline", "busy"], weights=[60, 20, 20])[0]
            cur.execute(
                "INSERT INTO drivers (name, status, latitude, longitude) "
                "VALUES (%s, %s, %s, %s) RETURNING driver_id",
                (rand_name(), status, lat, lng),
            )
            driver_id = cur.fetchone()["driver_id"]
            cur.execute(
                "INSERT INTO vehicles (driver_id, vehicle_type, plate_number) VALUES (%s, %s, %s)",
                (driver_id, random.choice(VEHICLES), f"MH12-AB-{1000 + i}"),
            )

        # Bookings (status 'requested'; Phase 3 will assign drivers)
        for _ in range(N_BOOKINGS):
            plat, plng = rand_point()
            dlat, dlng = rand_point()
            cur.execute(
                """INSERT INTO bookings (customer_id, pickup_address, pickup_lat, pickup_lng,
                       destination_address, dest_lat, dest_lng, vehicle_type, status)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'requested') RETURNING booking_id""",
                (random.randint(1, N_CUSTOMERS), random.choice(AREAS), plat, plng,
                 random.choice(AREAS), dlat, dlng, random.choice(VEHICLES)),
            )
            booking_id = cur.fetchone()["booking_id"]
            cur.execute(
                "INSERT INTO trip_events (booking_id, event_type) VALUES (%s, 'booking_created')",
                (booking_id,),
            )

    print(f"Inserted {N_CUSTOMERS} customers, {N_DRIVERS} drivers, {N_BOOKINGS} bookings.")


if __name__ == "__main__":
    main()
