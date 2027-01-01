from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from modules.slot_finder import Interval, find_common_slots, subtract_intervals


def _as_time(value):
    """MySQL returns TIME columns as timedelta. Convert them to a time object."""
    if isinstance(value, timedelta):
        return (datetime.min + value).time()
    return value


def local_to_utc(day: date, start, end, tz_name: str) -> list[Interval]:
    """Convert a local time range on one date into UTC (naive, to match the database)."""
    tz = ZoneInfo(tz_name)
    s = datetime.combine(day, _as_time(start), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    e = datetime.combine(day, _as_time(end), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    return [(s, e)]


def working_intervals(day: date, rules: list[dict], overrides: list[dict], tz_name: str) -> list[Interval]:
    """Working hours for one date. An override for that date replaces the weekly rules."""
    day_overrides = [o for o in overrides if o["override_date"] == day]
    if day_overrides:
        o = day_overrides[0]
        if not o["is_available"] or o["start_time"] is None:
            return []
        return local_to_utc(day, o["start_time"], o["end_time"], tz_name)

    result: list[Interval] = []
    for rule in rules:
        if rule["weekday"] == day.weekday():
            result += local_to_utc(day, rule["start_time"], rule["end_time"], tz_name)
    return result


def free_intervals(day: date, rules: list[dict], overrides: list[dict],
                   busy: list[Interval], tz_name: str) -> list[Interval]:
    """Working hours minus busy blocks, confirmed meetings, and personal plans."""
    return subtract_intervals(working_intervals(day, rules, overrides, tz_name), busy)


def _pad(intervals, minutes: int):
    """Widen each interval by `minutes` on both sides. Used for meeting buffers."""
    if not minutes:
        return list(intervals)
    pad = timedelta(minutes=minutes)
    return [(s - pad, e + pad) for s, e in intervals]


def _buffer_of(conn, user_id: int) -> int:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT buffer_minutes FROM users WHERE id = %s", (user_id,))
        row = cur.fetchone()
    finally:
        cur.close()
    return (row or {}).get("buffer_minutes") or 0


def _fetch_busy(conn, user_id: int, window_start: datetime, window_end: datetime):
    """Personal busy blocks and pending or confirmed meetings, as (start, end) pairs."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT start_at, end_at FROM busy_blocks "
            "WHERE user_id = %s AND end_at > %s AND start_at < %s",
            (user_id, window_start, window_end),
        )
        personal = [(r["start_at"], r["end_at"]) for r in cur.fetchall()]

        cur.execute(
            "SELECT DISTINCT m.start_at, m.end_at FROM meetings m "
            "LEFT JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE m.status IN ('pending', 'confirmed') AND (m.organizer_id = %s OR p.user_id = %s) "
            "AND m.end_at > %s AND m.start_at < %s",
            (user_id, user_id, window_start, window_end),
        )
        meetings = [(r["start_at"], r["end_at"]) for r in cur.fetchall()]
    finally:
        cur.close()
    return personal, meetings


def load_free_time(conn, user_id: int, day: date, tz_name: str) -> list[Interval]:
    """Read one user's rules, overrides, and busy times from MySQL and return free time in UTC."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT weekday, start_time, end_time FROM availability_rules WHERE user_id = %s",
            (user_id,),
        )
        rules = cur.fetchall()
        cur.execute(
            "SELECT override_date, is_available, start_time, end_time "
            "FROM availability_overrides WHERE user_id = %s AND override_date = %s",
            (user_id, day),
        )
        overrides = cur.fetchall()
    finally:
        cur.close()

    window_start, window_end = local_to_utc(day, time.min, time(23, 59, 59), tz_name)[0]
    personal, meetings = _fetch_busy(conn, user_id, window_start, window_end)
    busy = personal + _pad(meetings, _buffer_of(conn, user_id))
    return free_intervals(day, rules, overrides, busy, tz_name)


def find_common_slots_for_day(conn, people: list[tuple[int, str]], day: date,
                              duration_minutes: int, step_minutes: int = 30) -> list[Interval]:
    """
    people: a list of (user_id, timezone_name) pairs.
    Works for one-on-one (2 people) and group meetings (3 or more).
    Returns slots in UTC. Convert them to each user's timezone when showing them.
    """
    free_lists = [load_free_time(conn, user_id, day, tz) for user_id, tz in people]
    return find_common_slots(free_lists, duration_minutes, step_minutes)


# ---------- Saving and reading availability (used by the web pages) ----------

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _read(conn, sql, params=()):
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()


def _write(conn, sql, params=()):
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def _parse_clock(text):
    return datetime.strptime(text, "%H:%M").time()


def get_rules(conn, user_id):
    return _read(
        conn,
        "SELECT id, weekday, start_time, end_time FROM availability_rules "
        "WHERE user_id = %s ORDER BY weekday, start_time",
        (user_id,),
    )


def add_rule(conn, user_id, weekday, start_text, end_text):
    if not 0 <= weekday <= 6:
        raise ValueError("Pick a valid day")
    start, end = _parse_clock(start_text), _parse_clock(end_text)
    if end <= start:
        raise ValueError("End time must be after start time")
    _write(
        conn,
        "INSERT INTO availability_rules (user_id, weekday, start_time, end_time) "
        "VALUES (%s, %s, %s, %s)",
        (user_id, weekday, start, end),
    )


def delete_rule(conn, user_id, rule_id):
    _write(conn, "DELETE FROM availability_rules WHERE id = %s AND user_id = %s", (rule_id, user_id))


def get_overrides(conn, user_id):
    return _read(
        conn,
        "SELECT id, override_date FROM availability_overrides "
        "WHERE user_id = %s ORDER BY override_date",
        (user_id,),
    )


def add_day_off(conn, user_id, day_text):
    day = datetime.strptime(day_text, "%Y-%m-%d").date()
    _write(
        conn,
        "INSERT INTO availability_overrides (user_id, override_date, is_available) "
        "VALUES (%s, %s, 0)",
        (user_id, day),
    )


def delete_override(conn, user_id, override_id):
    _write(
        conn,
        "DELETE FROM availability_overrides WHERE id = %s AND user_id = %s",
        (override_id, user_id),
    )


def get_busy_blocks(conn, user_id):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return _read(
        conn,
        "SELECT id, start_at, end_at, label FROM busy_blocks "
        "WHERE user_id = %s AND end_at > %s ORDER BY start_at",
        (user_id, now),
    )


def add_busy_block(conn, user_id, start_text, end_text, label, tz_name):
    """start_text and end_text come from a datetime-local input, in the user's own timezone."""
    tz = ZoneInfo(tz_name)
    start_local = datetime.strptime(start_text, "%Y-%m-%dT%H:%M").replace(tzinfo=tz)
    end_local = datetime.strptime(end_text, "%Y-%m-%dT%H:%M").replace(tzinfo=tz)
    if end_local <= start_local:
        raise ValueError("End must be after start")
    start_utc = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = end_local.astimezone(timezone.utc).replace(tzinfo=None)
    _write(
        conn,
        "INSERT INTO busy_blocks (user_id, start_at, end_at, label) VALUES (%s, %s, %s, %s)",
        (user_id, start_utc, end_utc, label[:100] or None),
    )


def delete_busy_block(conn, user_id, block_id):
    _write(conn, "DELETE FROM busy_blocks WHERE id = %s AND user_id = %s", (block_id, user_id))


def load_busy_time(conn, user_id: int, day: date, tz_name: str) -> list[Interval]:
    """Busy time on one local date, in UTC, including meeting buffers. Used by the ranking step."""
    window_start, window_end = local_to_utc(day, time.min, time(23, 59, 59), tz_name)[0]
    personal, meetings = _fetch_busy(conn, user_id, window_start, window_end)
    return personal + _pad(meetings, _buffer_of(conn, user_id))