import uuid
from datetime import datetime, timedelta, timezone

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.recurring import create_series
from modules.reminders import cancel_and_notify, reminder_kind, send_due_reminders

TZ = "Asia/Kolkata"
PASSWORD = "secret123"
FUTURE_MONDAY = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST
NOW = datetime(2027, 2, 28, 12, 0)


# ---------- Pure tests (no database) ----------

def test_reminder_kind_within_an_hour():
    assert reminder_kind(NOW + timedelta(minutes=30), NOW) == "1h"


def test_reminder_kind_within_a_day():
    assert reminder_kind(NOW + timedelta(hours=5), NOW) == "24h"


def test_no_reminder_far_away():
    assert reminder_kind(NOW + timedelta(days=3), NOW) is None


def test_no_reminder_for_past_meetings():
    assert reminder_kind(NOW - timedelta(minutes=5), NOW) is None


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


def make_user(conn):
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


def confirmed_meeting_in(conn, organizer, invitee, start_utc):
    """A confirmed meeting placed directly, so the test controls its start time."""
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO meetings (organizer_id, title, duration_minutes, start_at, end_at, status) "
        "VALUES (%s, 'Reminder test', 30, %s, %s, 'confirmed')",
        (organizer, start_utc, start_utc + timedelta(minutes=30)),
    )
    meeting_id = cur.lastrowid
    for user_id in (organizer, invitee):
        cur.execute(
            "INSERT INTO meeting_participants (meeting_id, user_id, response) VALUES (%s, %s, 'accepted')",
            (meeting_id, user_id),
        )
    conn.commit()
    cur.close()
    return meeting_id


# ---------- Database tests ----------

def test_each_person_gets_a_reminder_only_once(db):
    alice, alice_email = make_user(db)
    bob, bob_email = make_user(db)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    confirmed_meeting_in(db, alice, bob, now + timedelta(minutes=30))

    first = []
    send_due_reminders(db, now=now, sender=first.append)
    mine = [m for m in first if m["To"] in (alice_email, bob_email)]
    assert len(mine) == 2
    assert all("Reminder" in m["Subject"] for m in mine)

    second = []
    send_due_reminders(db, now=now, sender=second.append)
    assert not any(m["To"] in (alice_email, bob_email) for m in second)


def test_cancelling_a_series_emails_the_invitee(db):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    sid = create_series(db, alice, "Cancel me", 30, FUTURE_MONDAY, "weekly", 2,
                        [(alice, TZ), (bob, TZ)], TZ)

    sent = []
    count = cancel_and_notify(db, sid, alice, sender=sent.append, now=datetime(2027, 2, 1))

    assert count == 2
    to_bob = [m for m in sent if m["To"] == bob_email]
    assert len(to_bob) == 2
    assert all("Cancelled" in m["Subject"] for m in to_bob)


def test_invitee_cannot_cancel_or_trigger_emails(db):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    sid = create_series(db, alice, "Keep me", 30, FUTURE_MONDAY, "weekly", 2,
                        [(alice, TZ), (bob, TZ)], TZ)

    sent = []
    count = cancel_and_notify(db, sid, bob, sender=sent.append, now=datetime(2027, 2, 1))

    assert count == 0
    assert not any(m["To"] == bob_email for m in sent)


# ---------- Web tests ----------

@pytest.fixture
def web(db, monkeypatch):
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    import modules.reminder_routes as reminder_routes
    import modules.reminders as reminders

    monkeypatch.setattr(reminder_routes, "get_connection", lambda: get_connection(test=True))
    monkeypatch.setattr(reminders, "send_email", lambda msg: None)
    return app_module.app.test_client()


def test_reminder_endpoint_refuses_without_token(web):
    assert web.get("/tasks/reminders").status_code == 403


def test_reminder_endpoint_refuses_wrong_token(web, monkeypatch):
    monkeypatch.setenv("REMINDER_TOKEN", "the-real-token")
    resp = web.get("/tasks/reminders", headers={"X-Task-Token": "guess"})
    assert resp.status_code == 403


def test_reminder_endpoint_runs_with_correct_token(web, monkeypatch):
    monkeypatch.setenv("REMINDER_TOKEN", "the-real-token")
    resp = web.get("/tasks/reminders", headers={"X-Task-Token": "the-real-token"})
    assert resp.status_code == 200
    assert "reminders_sent" in resp.get_json()