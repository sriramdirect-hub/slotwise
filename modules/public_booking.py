import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mysql.connector import IntegrityError

from modules.availability import find_common_slots_for_day, load_busy_time
from modules.ranking import rank_slots

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")


def validate_slug(text: str) -> str:
    """Normalise and check a public link name such as 'sriram-c'."""
    slug = (text or "").strip().lower()
    if not SLUG_PATTERN.match(slug) or slug.endswith("-") or "--" in slug:
        raise ValueError("Use 3 to 40 letters, numbers, or single hyphens, such as sriram-c")
    return slug


def valid_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown timezone")
    return name


def set_public_slug(conn, user_id: int, text: str) -> str:
    slug = validate_slug(text)
    cur = conn.cursor()
    try:
        cur.execute("UPDATE users SET public_slug = %s WHERE id = %s", (slug, user_id))
        conn.commit()
    except IntegrityError:
        conn.rollback()
        raise ValueError("That link name is already taken. Try another.")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
    return slug


def get_public_link(conn, user_id: int):
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT public_slug FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
        return row["public_slug"] if row else None
    finally:
        cur.close()


def get_host_by_slug(conn, slug: str):
    """The host behind a public link, or None. Only safe public details are returned."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, full_name, email, timezone, time_format FROM users WHERE public_slug = %s",
            (slug,),
        )
        return cur.fetchone()
    finally:
        cur.close()


def host_slots(conn, host: dict, day, duration_minutes: int):
    """The host's ranked open times for one day. Past times are removed."""
    slots = find_common_slots_for_day(conn, [(host["id"], host["timezone"])], day, duration_minutes)
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    slots = [s for s in slots if s[0] > now]
    busy = load_busy_time(conn, host["id"], day, host["timezone"])
    return rank_slots(slots, [host["timezone"]], [busy])