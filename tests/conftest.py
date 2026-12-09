"""Test setup. Tests NEVER touch your real data: they use a separate database called smartcab_test."""
import os

# Must happen BEFORE app.db is imported, because app.db reads DB_NAME when it loads.
os.environ["DB_NAME"] = "smartcab_test"

from pathlib import Path

import psycopg2
import pytest

from app.db import DB_CONFIG

ROOT = Path(__file__).resolve().parents[1]


def _ensure_test_database():
    cfg = {**DB_CONFIG, "dbname": "postgres"}
    conn = psycopg2.connect(**cfg)
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_CONFIG["dbname"],))
    if cur.fetchone() is None:
        cur.execute(f'CREATE DATABASE "{DB_CONFIG["dbname"]}"')
    cur.close()
    conn.close()


@pytest.fixture(scope="session")
def _test_database():
    assert DB_CONFIG["dbname"] == "smartcab_test"   # safety net: never run against real data
    _ensure_test_database()


@pytest.fixture()
def db(_test_database):
    """Gives every test a brand-new, empty set of tables."""
    conn = psycopg2.connect(**DB_CONFIG)
    with conn.cursor() as cur:
        cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        cur.execute((ROOT / "sql" / "schema.sql").read_text())
        cur.execute((ROOT / "sql" / "analytics_schema.sql").read_text())
        cur.execute((ROOT / "sql" / "webapp_schema.sql").read_text())
    conn.commit()
    conn.close()
