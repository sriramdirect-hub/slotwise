import uuid
from datetime import datetime

import pytest

import app as app_module
from config import get_connection
from modules.bookings import create_meeting

MEETING_DATE = "2027-03-01"
MEETING_START = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST = 04:30 UTC
TZ = "Asia/Kolkata"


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


def meeting_status(conn, meeting_id):
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT status, start_at FROM meetings WHERE id = %s", (meeting_id,))
    row = cur.fetchone()
    cur.close()
    return row


def latest_meeting_id(conn, organizer_id):
    cur = conn.cursor()
    cur.execute(
        "SELECT id FROM meetings WHERE organizer_id = %s ORDER BY id DESC LIMIT 1",
        (organizer_id,),
    )
    row = cur.fetchone()
    cur.close()
    return row[0]


def test_booking_page_finds_common_times(db, web):
    client, _ = web
    alice, _ = make_user(db)
    _, bob_email = make_user(db)
    login_as(client, alice)

    resp = client.get(f"/book?email={bob_email}&date={MEETING_DATE}&duration=30")

    assert resp.status_code == 200
    assert b"Times for you and" in resp.data
    assert b"No common free time" not in resp.data


def test_request_creates_pending_meeting_and_emails_invitee(db, web):
    client, sent = web
    alice, _ = make_user(db)
    _, bob_email = make_user(db)
    login_as(client, alice)

    resp = client.post("/book/create", data={
        "email": bob_email, "date": MEETING_DATE, "duration": "30",
        "title": "Web test", "start": "2027-03-01T04:30:00",
    }, follow_redirects=True)

    assert b"Meeting request sent" in resp.data
    mid = latest_meeting_id(db, alice)
    assert meeting_status(db, mid)["status"] == "pending"
    assert any(m["To"] == bob_email for m in sent)


def test_invitee_accepts_and_both_sides_are_emailed(db, web):
    client, sent = web
    alice, alice_email = make_user(db)
    bob, bob_email = make_user(db)
    mid = create_meeting(db, alice, "Web accept", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    login_as(client, bob)

    resp = client.post(f"/meetings/{mid}/respond", data={"response": "accepted"}, follow_redirects=True)

    assert b"Status: confirmed" in resp.data
    assert meeting_status(db, mid)["status"] == "confirmed"
    recipients = {m["To"] for m in sent}
    assert alice_email in recipients
    assert bob_email in recipients


def test_proposal_then_organizer_accepts_through_web(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    mid = create_meeting(db, alice, "Web propose", 30, MEETING_START, [(alice, TZ), (bob, TZ)])

    login_as(client, bob)
    resp = client.post(f"/meetings/{mid}/propose", data={"new_start": "2027-03-01T14:00"},
                       follow_redirects=True)
    assert b"New time sent" in resp.data

    login_as(client, alice)
    resp = client.post(f"/meetings/{mid}/proposal", data={"decision": "accept"}, follow_redirects=True)
    assert b"New time accepted" in resp.data
    assert meeting_status(db, mid)["start_at"] == datetime(2027, 3, 1, 8, 30)  # 14:00 IST


def test_uninvolved_user_is_refused(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    carol, _ = make_user(db)
    mid = create_meeting(db, alice, "Web refuse", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    login_as(client, carol)

    resp = client.post(f"/meetings/{mid}/respond", data={"response": "accepted"}, follow_redirects=True)

    assert b"no longer waiting" in resp.data
    assert meeting_status(db, mid)["status"] == "pending"


def test_dashboard_requires_login(web):
    client, _ = web
    resp = client.get("/dashboard")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_settings_saves_24_hour_format(db, web):
    client, _ = web
    alice, _ = make_user(db)
    login_as(client, alice)

    resp = client.post("/settings", data={"time_format": "24"}, follow_redirects=True)

    assert b"Time format updated" in resp.data
    cur = db.cursor()
    cur.execute("SELECT time_format FROM users WHERE id = %s", (alice,))
    assert cur.fetchone()[0] == "24"
    cur.close()


def test_unknown_email_is_reported(db, web):
    client, _ = web
    alice, _ = make_user(db)
    login_as(client, alice)

    resp = client.get(f"/book?email=nobody%40nowhere.test&date={MEETING_DATE}&duration=30")

    assert b"No Slotwise account uses that email" in resp.data