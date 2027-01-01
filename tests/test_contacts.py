import uuid
from datetime import datetime

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.bookings import create_meeting
from modules.contacts import get_contacts

TZ = "Asia/Kolkata"
PASSWORD = "secret123"
MON_1_MAR = datetime(2027, 3, 1, 4, 30)  # Monday 1 Mar 2027, 10:00 IST
MON_8_MAR = datetime(2027, 3, 8, 4, 30)  # Monday 8 Mar 2027, 10:00 IST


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


def test_contacts_lists_people_you_met(db):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    create_meeting(db, alice, "Contacts test", 30, MON_1_MAR, [(alice, TZ), (bob, TZ)])

    emails = [c["email"] for c in get_contacts(db, alice)]

    assert bob_email in emails


def test_contacts_never_include_yourself(db):
    alice, alice_email = make_user(db)
    bob, _ = make_user(db)
    create_meeting(db, alice, "Self test", 30, MON_1_MAR, [(alice, TZ), (bob, TZ)])

    emails = [c["email"] for c in get_contacts(db, alice)]

    assert alice_email not in emails


def test_new_user_has_no_contacts(db):
    carol, _ = make_user(db)
    assert get_contacts(db, carol) == []


def test_most_recent_contact_comes_first(db):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    carol, carol_email = make_user(db)
    create_meeting(db, alice, "Early", 30, MON_1_MAR, [(alice, TZ), (bob, TZ)])
    create_meeting(db, alice, "Later", 30, MON_8_MAR, [(alice, TZ), (carol, TZ)])

    emails = [c["email"] for c in get_contacts(db, alice)]

    assert emails.index(carol_email) < emails.index(bob_email)


def test_group_page_offers_the_picker(db, web):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    create_meeting(db, alice, "Picker test", 30, MON_1_MAR, [(alice, TZ), (bob, TZ)])
    login_as(web, alice)

    resp = web.get("/group")

    assert resp.status_code == 200
    assert b'data-target="group-emails"' in resp.data
    assert bob_email.encode() in resp.data


def test_book_page_has_email_suggestions(db, web):
    alice, _ = make_user(db)
    bob, bob_email = make_user(db)
    create_meeting(db, alice, "Suggest test", 30, MON_1_MAR, [(alice, TZ), (bob, TZ)])
    login_as(web, alice)

    resp = web.get("/book")

    assert resp.status_code == 200
    assert b'id="people-list"' in resp.data
    assert bob_email.encode() in resp.data