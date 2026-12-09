"""PostgreSQL connection helper. Run `python -m app.db` to test (Phase 1 deliverable)."""
import os
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": os.getenv("DB_PORT", "5432"),
    "dbname": os.getenv("DB_NAME", "smartcab"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "Hari"),  # change to your password
}


@contextmanager
def get_conn():
    """Yields a connection; commits on success, rolls back on error, always closes."""
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_cursor(conn):
    """Cursor that returns rows as dicts (easy to turn into JSON)."""
    return conn.cursor(cursor_factory=RealDictCursor)


if __name__ == "__main__":
    with get_conn() as conn:
        with get_cursor(conn) as cur:
            cur.execute("SELECT version() AS v;")
            print("Connected OK:", cur.fetchone()["v"])
