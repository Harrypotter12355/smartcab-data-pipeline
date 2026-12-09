"""Passwords and login sessions (standard library only)."""
import hashlib
import hmac
import secrets

from fastapi import Depends, Header, HTTPException

from app.db import get_conn, get_cursor


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 120_000)
    return f"{salt}${digest.hex()}"


def verify_password(password, stored):
    salt, expected = stored.split("$", 1)
    actual = hash_password(password, salt).split("$", 1)[1]
    return hmac.compare_digest(actual, expected)


def create_session(cur, account_id):
    token = secrets.token_urlsafe(32)
    cur.execute("INSERT INTO sessions (token, account_id) VALUES (%s, %s)", (token, account_id))
    return token


def get_current_account(authorization: str = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Please log in")
    token = authorization[7:].strip()
    with get_conn() as conn, get_cursor(conn) as cur:
        cur.execute(
            """SELECT a.account_id, a.role, a.ref_id, a.username
               FROM sessions s JOIN accounts a ON a.account_id = s.account_id
               WHERE s.token = %s""",
            (token,),
        )
        account = cur.fetchone()
    if account is None:
        raise HTTPException(status_code=401, detail="Session expired, please log in again")
    return account


def require_customer(account=Depends(get_current_account)):
    if account["role"] != "customer":
        raise HTTPException(status_code=403, detail="This is for customers only")
    return account


def require_driver(account=Depends(get_current_account)):
    if account["role"] != "driver":
        raise HTTPException(status_code=403, detail="This is for drivers only")
    return account
