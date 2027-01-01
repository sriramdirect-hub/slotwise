import uuid
from datetime import date, datetime

import pytest

import app as app_module
from config import get_connection
from modules.bookings import create_meeting, propose_new_time
from modules.group import local_label, parse_emails

TZ = "Asia/Kolkata"
DAY = date(2027, 3, 1)
MEETING_DATE = "2027-03-01"
START = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST = 04:30 UTC


# ---------- Pure tests (no database) ----------

def test_parse_emails_dedupes_and_flags_invalid():
    valid, invalid = parse_emails("A@x.com, a@x.com  bad-address\nb@y.org;c@z.net")
    assert valid == ["a@x.com", "b@y.org", "c@z.net"]
    assert invalid == ["bad-address"]


def test_local_label_supports_both_formats():
    assert local_label(START, TZ, "12") == "10:00 AM"
    assert local_label(START, TZ, "24") == "10:00"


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
    """Test client on the test database. Emails are recorded, not sent."""
    sent = []
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    import modules.group_routes as group_routes

    test_conn = lambda: get_connection(test=True)
    monkeypatch.setattr(app_module, "get_connection", test_conn)
    monkeypatch.setattr(app_module, "send_email", lambda msg: sent.append(msg))
    monkeypatch.setattr(group_routes, "get_connection", test_conn)
    monkeypatch.setattr(group_routes, "send_email", lambda msg: sent.append(msg))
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


def add_busy(conn, user_id, start_utc, end_utc):
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO busy_blocks (user_id, start_at, end_at) VALUES (%s, %s, %s)",
        (user_id, start_utc, end_utc),
    )
    conn.commit()
    cur.close()


# ---------- Database tests ----------

def test_heatmap_counts_free_people(db):
    from modules.group import availability_heatmap

    alice, _ = make_user(db)
    bob, _ = make_user(db)
    add_busy(db, bob, datetime(2027, 3, 1, 4, 30), datetime(2027, 3, 1, 5, 0))  # Bob busy 10:00-10:30 IST

    cells = availability_heatmap(db, [(alice, TZ), (bob, TZ)], DAY, 30, TZ)
    by_start = {c["start"]: c for c in cells}

    busy_cell = by_start[START]
    assert busy_cell["free"] == 1
    assert busy_cell["total"] == 2
    assert not busy_cell["all_free"]

    free_cell = by_start[datetime(2027, 3, 1, 5, 0)]
    assert free_cell["all_free"]


def test_group_page_shows_heatmap(db, web):
    client, _ = web
    alice, _ = make_user(db)
    _, bob_email = make_user(db)
    _, carol_email = make_user(db)
    login_as(client, alice)

    resp = client.get(f"/group?emails={bob_email},{carol_email}&date={MEETING_DATE}&duration=30")

    assert resp.status_code == 200
    assert b"When everyone could meet" in resp.data


def test_group_booking_creates_meeting_and_emails_everyone(db, web):
    client, sent = web
    alice, _ = make_user(db)
    _, bob_email = make_user(db)
    _, carol_email = make_user(db)
    login_as(client, alice)

    resp = client.post("/group/create", data={
        "emails": f"{bob_email}, {carol_email}",
        "date": MEETING_DATE,
        "duration": "30",
        "title": "Team sync",
        "start": "2027-03-01T04:30:00",
    }, follow_redirects=True)

    assert b"Group request sent" in resp.data

    cur = db.cursor()
    cur.execute("SELECT id FROM meetings WHERE organizer_id = %s ORDER BY id DESC LIMIT 1", (alice,))
    mid = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM meeting_participants WHERE meeting_id = %s", (mid,))
    assert cur.fetchone()[0] == 3  # organizer plus two invitees
    cur.close()

    recipients = {m["To"] for m in sent}
    assert {bob_email, carol_email} <= recipients


def test_group_proposal_checks_everyone(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    carol, _ = make_user(db)
    mid = create_meeting(db, alice, "Group propose", 30, START,
                         [(alice, TZ), (bob, TZ), (carol, TZ)])

    # Carol is busy at 14:00 IST (08:30-09:00 UTC)
    add_busy(db, carol, datetime(2027, 3, 1, 8, 30), datetime(2027, 3, 1, 9, 0))

    with pytest.raises(ValueError, match="doesn't work for everyone"):
        propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)