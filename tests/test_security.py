import uuid
from datetime import datetime, timedelta

import pytest
from werkzeug.security import generate_password_hash

import app as app_module
from config import get_connection
from modules.auth import authenticate
from modules.password_reset import (
    make_reset_token,
    read_reset_token,
    request_password_reset,
    reset_password,
)
from modules.rate_limit import MAX_FAILURES, LoginLimiter, limiter, login_key

SECRET = "test-secret-key"
NOW = datetime(2027, 1, 1, 12, 0)
PASSWORD = "secret123"


# ---------- Pure tests (no database) ----------

def test_account_locks_after_repeated_failures():
    lim = LoginLimiter()
    for _ in range(MAX_FAILURES):
        lim.record_failure("a@x.com", NOW)
    wait = lim.retry_after("a@x.com", NOW)
    assert wait is not None and wait > timedelta(minutes=9)


def test_old_failures_do_not_count():
    lim = LoginLimiter()
    for _ in range(MAX_FAILURES - 1):
        lim.record_failure("a@x.com", NOW)
    later = NOW + timedelta(minutes=20)
    lim.record_failure("a@x.com", later)
    assert lim.retry_after("a@x.com", later) is None


def test_lock_lifts_after_lockout_period():
    lim = LoginLimiter()
    for _ in range(MAX_FAILURES):
        lim.record_failure("a@x.com", NOW)
    assert lim.retry_after("a@x.com", NOW + timedelta(minutes=11)) is None


def test_successful_login_clears_failures():
    lim = LoginLimiter()
    for _ in range(MAX_FAILURES - 1):
        lim.record_failure("a@x.com", NOW)
    lim.record_success("a@x.com")
    lim.record_failure("a@x.com", NOW)
    assert lim.retry_after("a@x.com", NOW) is None


def test_login_key_ignores_case_and_spaces():
    assert login_key(" A@X.com ") == "a@x.com"


def test_reset_token_round_trip():
    token = make_reset_token(SECRET, 7, "x" * 60)
    assert read_reset_token(SECRET, token)["uid"] == 7


def test_reset_token_rejected_with_wrong_secret():
    token = make_reset_token(SECRET, 7, "x" * 60)
    assert read_reset_token("another-secret", token) is None


def test_expired_reset_token_is_rejected():
    token = make_reset_token(SECRET, 7, "x" * 60)
    assert read_reset_token(SECRET, token, max_age=-1) is None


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
        "INSERT INTO users (full_name, email, password_hash, timezone) VALUES (%s, %s, %s, 'Asia/Kolkata')",
        (email.split("@")[0], email, generate_password_hash(PASSWORD)),
    )
    user_id = cur.lastrowid
    conn.commit()
    cur.close()
    return user_id, email


def password_hash_of(conn, user_id):
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT password_hash FROM users WHERE id = %s", (user_id,))
    value = cur.fetchone()["password_hash"]
    cur.close()
    return value


# ---------- Database tests ----------

def test_reset_link_works_once(db):
    user_id, email = make_user(db)
    token = make_reset_token(SECRET, user_id, password_hash_of(db, user_id))

    reset_password(db, SECRET, token, "newpass123", "newpass123")
    assert authenticate(db, email, "newpass123") == user_id

    with pytest.raises(ValueError, match="already been used"):
        reset_password(db, SECRET, token, "another123", "another123")


def test_unknown_email_sends_nothing(db):
    sent = []
    ok = request_password_reset(db, f"nobody{uuid.uuid4().hex[:8]}@test.com",
                                SECRET, lambda t: f"http://example.com/reset/{t}", sent.append)
    assert ok is False
    assert sent == []


def test_known_email_gets_a_reset_link(db):
    _, email = make_user(db)
    sent = []
    ok = request_password_reset(db, email, SECRET,
                                lambda t: f"http://example.com/reset/{t}", sent.append)
    assert ok is True
    assert len(sent) == 1
    html = sent[0].get_body(preferencelist=("html",)).get_content()
    assert "http://example.com/reset/" in html


# ---------- Web tests ----------

@pytest.fixture
def web(db, monkeypatch):
    app_module.app.config["TESTING"] = True
    app_module.app.config["WTF_CSRF_ENABLED"] = False
    limiter.clear()
    monkeypatch.setattr(app_module, "get_connection", lambda: get_connection(test=True))
    sent = []
    monkeypatch.setattr(app_module, "send_email", lambda msg: sent.append(msg))
    return app_module.app.test_client()


def test_login_locks_after_repeated_wrong_passwords(db, web):
    _, email = make_user(db)
    for _ in range(MAX_FAILURES):
        web.post("/login", data={"email": email, "password": "wrong-one"})

    resp = web.post("/login", data={"email": email, "password": PASSWORD})

    assert resp.status_code == 429
    assert b"Too many failed attempts" in resp.data


def test_forgot_page_gives_same_message_for_any_email(web):
    resp = web.post("/forgot", data={"email": f"nobody{uuid.uuid4().hex[:8]}@test.com"},
                    follow_redirects=True)
    assert b"If an account exists" in resp.data


def test_reset_page_rejects_a_bad_link(web):
    resp = web.get("/reset/not-a-real-token")
    assert b"invalid or has expired" in resp.data


def test_reset_page_shows_form_for_a_good_link(db, web):
    user_id, _ = make_user(db)
    # Sign with the same key the running app uses, so the link is genuine
    app_secret = app_module.app.config["SECRET_KEY"]
    token = make_reset_token(app_secret, user_id, password_hash_of(db, user_id))

    resp = web.get(f"/reset/{token}")

    assert resp.status_code == 200
    assert b'name="new_password"' in resp.data