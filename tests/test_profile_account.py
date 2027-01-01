import uuid
from datetime import datetime

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.auth import authenticate
from modules.bookings import create_meeting
from modules.profile import (
    change_password,
    get_profile,
    get_stats,
    update_profile,
    validate_name,
    validate_timezone,
)

TZ = "Asia/Kolkata"
PASSWORD = "secret123"
MEETING_START = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST = 04:30 UTC


# ---------- Pure tests (no database) ----------

def test_name_spaces_are_collapsed():
    assert validate_name("  Sriram   C ") == "Sriram C"


@pytest.mark.parametrize("bad", ["", "A", "x" * 101])
def test_invalid_names_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_name(bad)


def test_valid_timezone_is_accepted():
    assert validate_timezone("Asia/Kolkata") == "Asia/Kolkata"


def test_unknown_timezone_is_rejected():
    with pytest.raises(ValueError):
        validate_timezone("Mars/Base")


# ---------- Database fixtures ----------

@pytest.fixture
def db():
    try:
        conn = get_connection(test=True)
    except Exception as err:
        pytest.skip(f"MySQL not reachable: {err}")
    yield conn
    cur = conn.cursor()
    cur.execute("DELETE FROM users WHERE email LIKE 'autotest%@test.com'")
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture
def web(db, monkeypatch):
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    monkeypatch.setattr(app_module, "get_connection", lambda: get_connection(test=True))
    return app_module.app.test_client()


def make_user(conn):
    """Create an account with Monday 09:00 to 18:00 working hours, so meetings can be booked."""
    email = f"autotest{uuid.uuid4().hex[:10]}@test.com"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (full_name, email, password_hash, timezone) VALUES (%s, %s, %s, %s)",
        (email.split("@")[0], email, generate_password_hash(PASSWORD), TZ),
    )
    user_id = cur.lastrowid
    cur.execute(
        "INSERT INTO availability_rules (user_id, weekday, start_time, end_time) "
        "VALUES (%s, 0, '09:00:00', '18:00:00')",
        (user_id,),
    )
    conn.commit()
    cur.close()
    return user_id, email


def login_as(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def session_cookie(response):
    return next(c for c in response.headers.getlist("Set-Cookie") if c.startswith("session="))


# ---------- Database tests ----------

def test_update_profile_saves_name_and_timezone(db):
    user_id, _ = make_user(db)
    update_profile(db, user_id, "New   Name", "America/New_York")
    profile = get_profile(db, user_id)
    assert profile["full_name"] == "New Name"
    assert profile["timezone"] == "America/New_York"


def test_change_password_needs_the_correct_current_one(db):
    user_id, _ = make_user(db)
    with pytest.raises(ValueError, match="Current password is incorrect"):
        change_password(db, user_id, "wrong-one", "newpass123", "newpass123")


def test_new_password_works_and_old_one_stops(db):
    user_id, email = make_user(db)
    change_password(db, user_id, PASSWORD, "newpass123", "newpass123")
    assert authenticate(db, email, "newpass123") == user_id
    assert authenticate(db, email, PASSWORD) is None