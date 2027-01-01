import uuid
from datetime import datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.recurring import (
    build_starts,
    cancel_series,
    create_series,
    respond_series,
    series_for_organizer,
    series_invites,
)

TZ = "Asia/Kolkata"
PASSWORD = "secret123"
FIRST = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST = 04:30 UTC


# ---------- Pure tests (no database) ----------

def test_weekly_starts_are_seven_days_apart():
    assert build_starts(FIRST, "weekly", 3) == [
        FIRST, FIRST + timedelta(days=7), FIRST + timedelta(days=14),
    ]


def test_daily_starts_are_one_day_apart():
    assert build_starts(FIRST, "daily", 2)[1] == FIRST + timedelta(days=1)


@pytest.mark.parametrize("count", [1, 13])
def test_occurrence_count_limits(count):
    with pytest.raises(ValueError, match="occurrences"):
        build_starts(FIRST, "weekly", count)


def test_unknown_frequency_is_rejected():
    with pytest.raises(ValueError, match="daily or weekly"):
        build_starts(FIRST, "monthly", 3)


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
    sent = []
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    import modules.recurring_routes as recurring_routes

    test_conn = lambda: get_connection(test=True)
    monkeypatch.setattr(app_module, "get_connection", test_conn)
    monkeypatch.setattr(recurring_routes, "get_connection", test_conn)
    monkeypatch.setattr(app_module, "send_email", lambda msg: sent.append(msg))
    monkeypatch.setattr(recurring_routes, "send_email", lambda msg: sent.append(msg))
    return app_module.app.test_client(), sent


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


def add_busy(conn, user_id, start_utc, end_utc):
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO busy_blocks (user_id, start_at, end_at) VALUES (%s, %s, %s)",
        (user_id, start_utc, end_utc),
    )
    conn.commit()
    cur.close()


def count(conn, sql, params):
    cur = conn.cursor()
    cur.execute(sql, params)
    value = cur.fetchone()[0]
    cur.close()
    return value


def login_as(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


# ---------- Database tests ----------

def test_weekly_series_creates_linked_meetings(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    sid = create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                        [(alice, TZ), (bob, TZ)], TZ)
    assert count(db, "SELECT COUNT(*) FROM meetings WHERE series_id = %s", (sid,)) == 3


def test_clashing_occurrence_saves_nothing(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    # Bob is busy on the second Monday, 10:00 to 10:30 IST
    add_busy(db, bob, datetime(2027, 3, 8, 4, 30), datetime(2027, 3, 8, 5, 0))

    with pytest.raises(ValueError, match="doesn't work for everyone"):
        create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                      [(alice, TZ), (bob, TZ)], TZ)

    assert count(db, "SELECT COUNT(*) FROM meeting_series WHERE organizer_id = %s", (alice,)) == 0


def test_invitee_accepts_whole_series(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    sid = create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                        [(alice, TZ), (bob, TZ)], TZ)

    assert respond_series(db, sid, bob, "accepted") == 3
    assert count(db, "SELECT COUNT(*) FROM meetings WHERE series_id = %s AND status = 'confirmed'",
                 (sid,)) == 3


def test_series_invites_groups_occurrences(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                  [(alice, TZ), (bob, TZ)], TZ)

    invites = series_invites(db, bob)

    assert len(invites) == 1
    assert len(invites[0]["meeting_ids"]) == 3


def test_organizer_can_cancel_upcoming_occurrences(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    sid = create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                        [(alice, TZ), (bob, TZ)], TZ)

    assert cancel_series(db, sid, alice) == 3
    assert count(db, "SELECT COUNT(*) FROM meetings WHERE series_id = %s AND status = 'cancelled'",
                 (sid,)) == 3


def test_only_the_organizer_can_cancel(db):
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    carol, _ = make_user(db)
    sid = create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                        [(alice, TZ), (bob, TZ)], TZ)

    assert cancel_series(db, sid, carol) == 0


# ---------- Web tests ----------

def test_recurring_page_creates_series(db, web):
    client, _ = web
    alice, _ = make_user(db)
    _, bob_email = make_user(db)
    login_as(client, alice)

    resp = client.post("/recurring", data={
        "emails": bob_email,
        "first": "2027-03-01T10:00",
        "frequency": "weekly",
        "count": "3",
        "duration": "30",
        "title": "Weekly sync",
    }, follow_redirects=True)

    assert b"Recurring request sent" in resp.data
    assert len(series_for_organizer(db, alice)) == 1


def test_invitee_dashboard_shows_recurring_request(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    create_series(db, alice, "Weekly sync", 30, FIRST, "weekly", 3,
                  [(alice, TZ), (bob, TZ)], TZ)
    login_as(client, bob)

    resp = client.get("/dashboard")

    assert resp.status_code == 200
    assert b"Recurring requests" in resp.data
    assert b"Weekly sync" in resp.data


def test_outsider_cannot_cancel_a_series(db, web):
    client, _ = web
    alice, _ = make_user(db)
    bob, _ = make_user(db)
    carol, _ = make_user(db)
    sid = create_series(db, alice, "Standup", 30, FIRST, "weekly", 3,
                        [(alice, TZ), (bob, TZ)], TZ)
    login_as(client, carol)

    resp = client.post(f"/recurring/{sid}/cancel", follow_redirects=True)

    assert b"Nothing upcoming to cancel" in resp.data
    assert count(db, "SELECT COUNT(*) FROM meetings WHERE series_id = %s AND status = 'pending'",
                 (sid,)) == 3