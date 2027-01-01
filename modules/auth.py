from functools import wraps
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import flash, redirect, session, url_for
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash


def create_user(conn, full_name: str, email: str, password: str, tz_name: str) -> int:
    """Create an account with a hashed password. Returns the new user ID."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        raise ValueError("Unknown timezone, for example Asia/Kolkata")

    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO users (full_name, email, password_hash, timezone) VALUES (%s, %s, %s, %s)",
            (full_name, email.lower(), generate_password_hash(password), tz_name),
        )
        conn.commit()
        return cur.lastrowid
    except IntegrityError:
        conn.rollback()
        raise ValueError("An account with this email already exists")
    finally:
        cur.close()


def authenticate(conn, email: str, password: str) -> int | None:
    """Return the user ID if the email and password match, otherwise None."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT id, password_hash FROM users WHERE email = %s", (email.lower(),))
        row = cur.fetchone()
    finally:
        cur.close()
    if row and check_password_hash(row["password_hash"], password):
        return row["id"]
    return None


def get_user_timezone(conn, user_id: int) -> str:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT timezone FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()["timezone"]
    finally:
        cur.close()


def login_required(view):
    """Send visitors who aren't logged in to the login page."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper



def get_user_settings(conn, user_id: int) -> dict:
    """Return the user's timezone and time format."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT timezone, time_format FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()
    finally:
        cur.close()


def set_time_format(conn, user_id: int, fmt: str) -> None:
    if fmt not in ("12", "24"):
        raise ValueError("Choose 12-hour or 24-hour format")
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET time_format = %s WHERE id = %s", (fmt, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()

def get_user_settings(conn, user_id: int) -> dict:
    """Return the user's timezone and time format."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT timezone, time_format FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()
    finally:
        cur.close()


def set_time_format(conn, user_id: int, fmt: str) -> None:
    if fmt not in ("12", "24"):
        raise ValueError("Choose 12-hour or 24-hour format")
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET time_format = %s WHERE id = %s", (fmt, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()