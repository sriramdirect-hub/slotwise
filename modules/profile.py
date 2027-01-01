from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from werkzeug.security import check_password_hash, generate_password_hash

MIN_PASSWORD = 8


def validate_name(text: str) -> str:
    name = " ".join((text or "").split())
    if len(name) < 2 or len(name) > 100:
        raise ValueError("Name must be between 2 and 100 characters")
    return name


def validate_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown timezone, for example Asia/Kolkata")
    return name


def get_profile(conn, user_id: int):
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT full_name, email, timezone, time_format, buffer_minutes, public_slug, created_at "
            "FROM users WHERE id = %s",
            (user_id,),
        )
        return cur.fetchone()
    finally:
        cur.close()


def get_stats(conn, user_id: int) -> dict:
    """Counts of meetings this user organised, was invited to, and has coming up."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT COALESCE(SUM(m.organizer_id = %s), 0) AS organised, "
            "COUNT(*) AS total, "
            "COALESCE(SUM(m.status = 'confirmed' AND m.start_at >= %s), 0) AS upcoming "
            "FROM meetings m JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE p.user_id = %s",
            (user_id, now, user_id),
        )
        row = cur.fetchone()
    finally:
        cur.close()
    organised = int(row["organised"])
    total = int(row["total"])
    return {
        "organised": organised,
        "invited": total - organised,
        "upcoming": int(row["upcoming"]),
    }


def update_profile(conn, user_id: int, full_name: str, tz_name: str) -> None:
    name = validate_name(full_name)
    tz = validate_timezone((tz_name or "").strip())
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET full_name = %s, timezone = %s WHERE id = %s", (name, tz, user_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def change_password(conn, user_id: int, current: str, new: str, confirm: str) -> None:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT password_hash FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
    finally:
        cur.close()

    if not row or not check_password_hash(row["password_hash"], current or ""):
        raise ValueError("Current password is incorrect")
    if len(new or "") < MIN_PASSWORD:
        raise ValueError("New password must be at least 8 characters")
    if new != confirm:
        raise ValueError("The new passwords don't match")
    if new == current:
        raise ValueError("Choose a password different from your current one")

    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (generate_password_hash(new), user_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()