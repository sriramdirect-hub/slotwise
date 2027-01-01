import uuid
from datetime import datetime

import pytest

from config import get_connection
from modules.bookings import (
    create_meeting,
    decide_proposal,
    get_invite,
    propose_new_time,
    respond_to_meeting,
)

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


def make_user(conn, name):
    email = f"autotest{uuid.uuid4().hex[:10]}@test.com"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (full_name, email, password_hash, timezone) VALUES (%s, %s, 'x', %s)",
        (name, email, TZ),
    )
    user_id = cur.lastrowid
    cur.execute(
        "INSERT INTO availability_rules (user_id, weekday, start_time, end_time) "
        "VALUES (%s, 0, '09:00:00', '18:00:00')",
        (user_id,),
    )
    conn.commit()
    cur.close()
    return user_id


def new_meeting(conn):
    alice = make_user(conn, "Alice Auto")
    bob = make_user(conn, "Bob Auto")
    mid = create_meeting(conn, alice, "Auto test", 30, MEETING_START, [(alice, TZ), (bob, TZ)])
    return alice, bob, mid


def meeting_row(conn, meeting_id):
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT status, start_at, end_at FROM meetings WHERE id = %s", (meeting_id,))
    row = cur.fetchone()
    cur.close()
    return row


def test_accept_confirms_meeting(db):
    alice, bob, mid = new_meeting(db)
    assert respond_to_meeting(db, mid, bob, "accepted") == "confirmed"
    assert meeting_row(db, mid)["status"] == "confirmed"


def test_double_booking_is_blocked(db):
    alice, bob, mid = new_meeting(db)
    respond_to_meeting(db, mid, bob, "accepted")
    with pytest.raises(ValueError, match="not free"):
        create_meeting(db, alice, "Clash", 30, MEETING_START, [(alice, TZ), (bob, TZ)])


def test_proposal_then_organizer_accepts_moves_meeting(db):
    alice, bob, mid = new_meeting(db)
    new_start, _new_end = propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)
    assert new_start == datetime(2027, 3, 1, 8, 30)  # 14:00 IST

    result = decide_proposal(db, mid, alice, "accept")
    assert result["status"] == "confirmed"

    row = meeting_row(db, mid)
    assert row["status"] == "confirmed"
    assert row["start_at"] == datetime(2027, 3, 1, 8, 30)
    assert row["end_at"] == datetime(2027, 3, 1, 9, 0)


def test_declined_proposal_returns_request_to_invitee(db):
    alice, bob, mid = new_meeting(db)
    propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)
    result = decide_proposal(db, mid, alice, "decline")
    assert result["status"] == "pending"
    assert get_invite(db, mid, bob) is not None


def test_overlapping_proposal_is_rejected(db):
    alice, bob, mid = new_meeting(db)
    with pytest.raises(ValueError, match="overlap"):
        propose_new_time(db, mid, bob, "2027-03-01T10:15", TZ)


def test_proposal_outside_working_hours_is_rejected(db):
    alice, bob, mid = new_meeting(db)
    with pytest.raises(ValueError, match="doesn't work for everyone"):
        propose_new_time(db, mid, bob, "2027-03-01T20:00", TZ)


def test_uninvolved_user_cannot_propose(db):
    alice, bob, mid = new_meeting(db)
    carol = make_user(db, "Carol Auto")
    with pytest.raises(ValueError, match="can no longer be changed"):
        propose_new_time(db, mid, carol, "2027-03-01T14:00", TZ)


def test_invitee_accepts_original_while_proposal_waits(db):
    alice, bob, mid = new_meeting(db)
    propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)
    assert respond_to_meeting(db, mid, bob, "accepted") == "confirmed"

    row = meeting_row(db, mid)
    assert row["status"] == "confirmed"
    assert row["start_at"] == MEETING_START  # the original time stays


def test_invitee_replaces_an_existing_proposal(db):
    alice, bob, mid = new_meeting(db)
    propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)
    propose_new_time(db, mid, bob, "2027-03-01T15:00", TZ)  # 15:00 IST = 09:30 UTC
    decide_proposal(db, mid, alice, "accept")
    assert meeting_row(db, mid)["start_at"] == datetime(2027, 3, 1, 9, 30)


def test_organizer_cannot_accept_proposal_after_invitee_accepted_original(db):
    alice, bob, mid = new_meeting(db)
    propose_new_time(db, mid, bob, "2027-03-01T14:00", TZ)
    respond_to_meeting(db, mid, bob, "accepted")
    with pytest.raises(ValueError, match="no longer available"):
        decide_proposal(db, mid, alice, "accept")