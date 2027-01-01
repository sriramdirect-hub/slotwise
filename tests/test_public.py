import uuid
from datetime import datetime

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.public_booking import get_host_by_slug, validate_slug

TZ = "Asia/Kolkata"
DAY = "2027-03-01"
PASSWORD = "secret123"


# ---------- Pure tests (no database) ----------

def test_valid_slug_is_normalised():
    assert validate_slug("Sriram-C") == "sriram-c"
    assert validate_slug("abc") == "abc"


@pytest.mark.parametrize("bad", ["ab", "-abc", "abc-", "a--b", "has space", "x" * 41, ""])
def test_invalid_slugs_are_rejected(bad):
    with pytest.raises(ValueError):
        validate_slug(bad)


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
    import modules.public_routes as public_routes

    monkeypatch.setattr(public_routes, "get_connection", lambda: get_connection(test=True))
    monkeypatch.setattr(public_routes, "send_email", lambda msg: sent.append(msg))
    return app_module.app.test_client(), sent


def make_user(conn, slug=None):
    email = f"autotest{uuid.uuid4().hex[:10]}@test.com"
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO users (full_name, email, password_hash, timezone, public_slug) "
        "VALUES (%s, %s, %s, %s, %s)",
        (email.split("@")[0], email, generate_password_hash(PASSWORD), TZ, slug),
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


def make_host(conn):
    slug = f"host-{uuid.uuid4().hex[:8]}"
    user_id, email = make_user(conn, slug=slug)
    return user_id, email, slug


def login_as(client, user_id):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def meeting_count_for(conn, organizer_id):
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM meetings WHERE organizer_id = %s", (organizer_id,))
    count = cur.fetchone()[0]
    cur.close()
    return count


# ---------- Web tests ----------

def test_public_page_shows_host_times(db, web):
    client, _ = web
    _, _, slug = make_host(db)

    resp = client.get(f"/u/{slug}?date={DAY}&duration=30&tz={TZ}")

    assert resp.status_code == 200
    assert b"Available times" in resp.data
    assert b"Request a time" in resp.data


def test_unknown_link_is_404(web):
    client, _ = web
    assert client.get("/u/no-such-host-xyz").status_code == 404


def test_visitor_with_login_sends_request(db, web):
    client, sent = web
    _, host_email, slug = make_host(db)
    visitor_id, visitor_email = make_user(db)

    resp = client.post(f"/u/{slug}/request", data={
        "start": "2027-03-01T04:30:00",
        "email": visitor_email,
        "password": PASSWORD,
        "title": "Intro call",
        "date": DAY,
        "duration": "30",
        "tz": TZ,
    }, follow_redirects=True)

    assert b"Request sent" in resp.data
    assert meeting_count_for(db, visitor_id) == 1
    assert any(m["To"] == host_email for m in sent)


def test_wrong_password_is_refused(db, web):
    client, _ = web
    _, _, slug = make_host(db)
    visitor_id, visitor_email = make_user(db)

    resp = client.post(f"/u/{slug}/request", data={
        "start": "2027-03-01T04:30:00",
        "email": visitor_email,
        "password": "wrong-password",
        "date": DAY,
        "duration": "30",
        "tz": TZ,
    }, follow_redirects=True)

    assert b"Log in with your Slotwise account" in resp.data
    assert meeting_count_for(db, visitor_id) == 0


def test_host_can_save_public_link(db, web):
    client, _ = web
    host_id, _ = make_user(db)
    slug = f"link-{uuid.uuid4().hex[:8]}"
    login_as(client, host_id)

    resp = client.post("/public-link", data={"slug": slug}, follow_redirects=True)

    assert b"Your public booking link is saved" in resp.data
    assert get_host_by_slug(db, slug)["id"] == host_id


def test_duplicate_link_name_is_rejected(db, web):
    client, _ = web
    _, _, taken = make_host(db)
    other_id, _ = make_user(db)
    login_as(client, other_id)

    resp = client.post("/public-link", data={"slug": taken}, follow_redirects=True)

    assert b"already taken" in resp.data