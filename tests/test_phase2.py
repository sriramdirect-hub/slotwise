import uuid
from datetime import date, datetime

import pytest

import app as app_module
from config import get_connection
from modules.availability import _pad, load_free_time
from modules.bookings import create_meeting, respond_to_meeting
from modules.ics_export import build_ics

TZ = "Asia/Kolkata"
MEETING_DAY = date(2027, 3, 1)
MEETING_START = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST = 04:30 UTC


# ---------- Pure tests (no database) ----------

def test_ics_has_required_fields():
    ics = build_ics(7, "Project sync", MEETING_START, datetime(2027, 3, 1, 5, 0), "Alice")
    for line in ("BEGIN:VCALENDAR", "BEGIN:VEVENT", "END:VEVENT", "END:VCALENDAR"):
        assert line in ics
    assert "UID:slotwise-7@" in ics


def test_ics_escapes_special_characters():
    ics = build_ics(1, "Hi, team; plan", MEETING_START, datetime(2027, 3, 1, 5, 0), "Alice")
    assert "SUMMARY:Hi\\, team\\; plan" in ics


def test_ics_uses_utc_timestamps():
    ics = build_ics(1, "Sync", MEETING_START, datetime(2027, 3, 1, 5, 0), "Alice")
    assert "DTSTART:20270301T043000Z" in ics
    assert "DTEND:20270301T050000Z" in ics


def test_long_lines_are_folded():
    ics = build_ics(1, "x" * 200, MEETING_START, datetime(2027, 3, 1, 5, 0), "Alice")
    assert max(len(line) for line in ics.split("\r\n")) <= 75


def test_pad_adds_minutes_on_both_sides():
    start, end = datetime(2027, 3, 1, 4, 30), datetime(2027, 3, 1, 5, 0)
    assert _pad([(start, end)], 15) == [(datetime(2027, 3, 1, 4, 15), datetime(2027, 3, 1, 5, 15))]
    assert _pad([(start, end)], 0) == [(start, end)]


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
    """A test client wired to the test database. Emails are recorded, not sent."""
    sent = []
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    monkeypatch.setattr(app_module, "get_connection", lambda: get_connection(test=True))
    monkeypatch.setattr(app_module, "send_email", lambda msg: sent.append(msg))
    return app_module.app.test_client(), sent


def make_user(conn):
    email = f"autotest{uuid.uuid4().hex[:10]}@test.com"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (full_name, email, password_hash, timezone) VALUES (%s, %s, 'x', %s)",
        (email.split("@")[0], email, TZ),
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


# ---------- Database test ----------

def test_buffer_removes_time_around_meetings(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    create_meeting(db, alice, "Buffer test", 30, MEETING_START, [(alice, TZ), (bob, TZ)])

    cur = db.cursor()
    cur.execute("UPDATE users SET buffer_minutes = 15 WHERE id = %s", (alice,))
    db.commit()
    cur.close()

    free = load_free_time(db, alice, MEETING_DAY, TZ)
    blocked_start = datetime(2027, 3, 1, 4, 15)
    blocked_end = datetime(2027, 3, 1, 4, 45)
    assert not any(s < blocked_end and e > blocked_start for s, e in free)


# ---------- Web tests ----------

def test_calendar_page_loads(web, db):
    client, _ = web
    alice, _ = make_user(db)
    login_as(client, alice)
    resp = client.get("/calendar")
    assert resp.status_code == 200
    assert b"fullcalendar" in resp.data


def test_calendar_events_lists_meetings(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    create_meeting(db, alice, "Cal test", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    login_as(client, alice)

    resp = client.get("/calendar/events")

    assert resp.status_code == 200
    events = resp.get_json()
    assert isinstance(events, list)
    match = next(e for e in events if "Cal test" in e["title"])
    assert match["start"] == "2027-03-01T10:00:00"  # shown in Alice's own timezone


def test_confirmed_meeting_downloads_ics(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    mid = create_meeting(db, alice, "ICS test", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    respond_to_meeting(db, mid, bob, "accepted")
    login_as(client, alice)

    resp = client.get(f"/meetings/{mid}/ics")

    assert resp.status_code == 200
    assert resp.mimetype == "text/calendar"
    assert b"BEGIN:VEVENT" in resp.data
    assert b"DTSTART:20270301T043000Z" in resp.data


def test_outsider_cannot_download_ics(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    carol, _ = make_user(db)
    mid = create_meeting(db, alice, "Private", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    respond_to_meeting(db, mid, bob, "accepted")
    login_as(client, carol)

    resp = client.get(f"/meetings/{mid}/ics")

    assert resp.status_code == 404


def test_settings_saves_buffer(db, web):
    client, _ = web
    alice, _ = make_user(db)
    login_as(client, alice)

    resp = client.post("/settings", data={"time_format": "12", "buffer_minutes": "15"},
                       follow_redirects=True)

    assert b"Time format updated" in resp.data
    cur = db.cursor()
    cur.execute("SELECT buffer_minutes FROM users WHERE id = %s", (alice,))
    assert cur.fetchone()[0] == 15
    cur.close()