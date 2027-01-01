from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import generate_password_hash

from modules.notifications import _build

RESET_MAX_AGE = 3600  # seconds: one hour
SALT = "slotwise-password-reset"
MIN_PASSWORD = 8


def _serializer(secret: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=SALT)


def _fingerprint(password_hash: str) -> str:
    """Part of the current password hash. Changing the password changes it, which invalidates old links."""
    return password_hash[-16:]


def make_reset_token(secret: str, user_id: int, password_hash: str) -> str:
    return _serializer(secret).dumps({"uid": user_id, "fp": _fingerprint(password_hash)})


def read_reset_token(secret: str, token: str, max_age: int = RESET_MAX_AGE):
    """The token's data if it is genuine and fresh, otherwise None."""
    try:
        return _serializer(secret).loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def _user_by_email(conn, email: str):
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, full_name, email, password_hash FROM users WHERE email = %s",
            ((email or "").strip().lower(),),
        )
        return cur.fetchone()
    finally:
        cur.close()


def request_password_reset(conn, email: str, secret: str, link_for, sender) -> bool:
    """
    Email a reset link if the account exists. The caller always shows the same message,
    so the form can't be used to discover which emails have accounts.
    Returns True only if an email was sent.
    """
    user = _user_by_email(conn, email)
    if not user:
        return False
    token = make_reset_token(secret, user["id"], user["password_hash"])
    msg = _build(
        user["email"],
        "Reset your Slotwise password",
        "Reset your password",
        "A link to reset your Slotwise password",
        [
            "We received a request to reset the password for your Slotwise account.",
            "The link works for one hour and can be used once.",
            "If you didn't ask for this, ignore this email. Your password won't change.",
        ],
        "Choose a new password",
        link_for(token),
    )
    try:
        sender(msg)
        return True
    except Exception:
        return False


def reset_password(conn, secret: str, token: str, new: str, confirm: str) -> None:
    data = read_reset_token(secret, token)
    if not data:
        raise ValueError("This reset link is invalid or has expired. Request a new one.")

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT password_hash FROM users WHERE id = %s", (data["uid"],))
        row = cur.fetchone()
    finally:
        cur.close()
    if not row or _fingerprint(row["password_hash"]) != data["fp"]:
        raise ValueError("This reset link has already been used. Request a new one if you still need to.")

    if len(new or "") < MIN_PASSWORD:
        raise ValueError("Password must be at least 8 characters")
    if new != confirm:
        raise ValueError("The passwords don't match")

    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (generate_password_hash(new), data["uid"]),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()