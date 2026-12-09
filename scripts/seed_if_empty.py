"""Adds the fake customers / drivers / bookings ONLY if the database is empty.
Airflow runs this as the first task, so a brand-new Docker database sets itself up."""
from app.db import get_conn, get_cursor
from scripts import generate_data


def main():
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute("SELECT COUNT(*) AS n FROM customers")
        n = cur.fetchone()["n"]
    if n == 0:
        print("Database is empty -> adding sample data")
        generate_data.main()
    else:
        print(f"Database already has {n} customers -> nothing to do")


if __name__ == "__main__":
    main()
