from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from modules.availability import load_free_time
from modules.bookings import _covers, respond_to_meeting

MIN_OCCURRENCES = 2
MAX_OCCURRENCES = 12
# Fixed steps in UTC. This is exact for timezones without daylight saving changes, such as India.
STEPS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


def build_starts(first_utc: datetime, frequency: str, count: int) -> list[datetime]:
    """Start time of every occurrence, in UTC."""
    if frequency not in STEPS:
        raise ValueError("Choose daily or weekly")
    if not MIN_OCCURRENCES <= count <= MAX_OCCURRENCES:
        raise ValueError(f"Choose between {MIN_OCCURRENCES} and {MAX_OCCURRENCES} occurrences")
    step = STEPS[frequency]
    return [first_utc + step * i for i in range(count)]


def _first_person_not_free(conn, start, end, people):
    """Return the user ID of the first person who isn't free, or None if everyone is free."""
    for user_id, tz in people:
        local_day = start.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz)).date()
        free = load_free_time(conn, user_id, local_day, tz)
        if not _covers(free, start, end):
            return user_id
    return None


def create_series(conn, organizer_id: int, title: str, duration_minutes: int,
                  first_start_utc: datetime, frequency: str, count: int,
                  people: list[tuple[int, str]], organizer_tz: str) -> int:
    """
    Check every occurrence first. If any one clashes, nothing is saved.
    people: (user_id, timezone) for everyone, including the organizer.
    """
    starts = build_starts(first_start_utc, frequency, count)
    if first_start_utc <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise ValueError("That time has already passed")

    length = timedelta(minutes=duration_minutes)
    for start in starts:
        if _first_person_not_free(conn, start, start + length, people) is not None:
            local = start.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(organizer_tz))
            raise ValueError(
                f"The {local:%d %b %Y, %H:%M} meeting doesn't work for everyone. "
                "Change the start time, frequency, or number of meetings."
            )

    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO meeting_series (organizer_id, title, duration_minutes, frequency) "
            "VALUES (%s, %s, %s, %s)",
            (organizer_id, title, duration_minutes, frequency),
        )
        series_id = cur.lastrowid
        for start in starts:
            cur.execute(
                "INSERT INTO meetings (organizer_id, title, duration_minutes, start_at, end_at, status, series_id) "
                "VALUES (%s, %s, %s, %s, %s, 'pending', %s)",
                (organizer_id, title, duration_minutes, start, start + length, series_id),
            )
            meeting_id = cur.lastrowid
            for user_id, _tz in people:
                response = "accepted" if user_id == organizer_id else "invited"
                cur.execute(
                    "INSERT INTO meeting_participants (meeting_id, user_id, response) VALUES (%s, %s, %s)",
                    (meeting_id, user_id, response),
                )
        conn.commit()
        return series_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def series_for_organizer(conn, organizer_id: int, now: datetime | None = None) -> list[dict]:
    """The recurring series this user organised, with counts of upcoming meetings."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT s.id, s.title, s.frequency, COUNT(m.id) AS occurrences, "
            "MIN(m.start_at) AS first_start, "
            "SUM(CASE WHEN m.status IN ('pending', 'confirmed') AND m.start_at >= %s THEN 1 ELSE 0 END) AS upcoming "
            "FROM meeting_series s LEFT JOIN meetings m ON m.series_id = s.id "
            "WHERE s.organizer_id = %s "
            "GROUP BY s.id, s.title, s.frequency ORDER BY s.id DESC",
            (now, organizer_id),
        )
        rows = cur.fetchall()
    finally:
        cur.close()
    for row in rows:
        row["upcoming"] = int(row["upcoming"] or 0)
    return rows


def series_invites(conn, user_id: int) -> list[dict]:
    """Series this user was invited to that still need a reply, grouped by series."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT s.id AS series_id, s.title, s.frequency, u.full_name AS organizer_name, "
            "m.id AS meeting_id, m.start_at "
            "FROM meeting_participants p "
            "JOIN meetings m ON m.id = p.meeting_id "
            "JOIN meeting_series s ON s.id = m.series_id "
            "JOIN users u ON u.id = s.organizer_id "
            "WHERE p.user_id = %s AND p.response IN ('invited', 'proposed_new_time') "
            "AND m.status = 'pending' "
            "ORDER BY s.id, m.start_at",
            (user_id,),
        )
        rows = cur.fetchall()
    finally:
        cur.close()

    grouped = {}
    for r in rows:
        entry = grouped.setdefault(r["series_id"], {
            "series_id": r["series_id"],
            "title": r["title"],
            "frequency": r["frequency"],
            "organizer_name": r["organizer_name"],
            "first_start": r["start_at"],
            "meeting_ids": [],
        })
        entry["meeting_ids"].append(r["meeting_id"])
    return list(grouped.values())


def respond_series(conn, series_id: int, user_id: int, response: str) -> int:
    """Accept or decline every waiting occurrence in a series. Returns how many were answered."""
    if response not in ("accepted", "declined"):
        raise ValueError("Invalid response")
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT m.id FROM meetings m JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE m.series_id = %s AND p.user_id = %s "
            "AND p.response IN ('invited', 'proposed_new_time') AND m.status = 'pending'",
            (series_id, user_id),
        )
        ids = [r["id"] for r in cur.fetchall()]
    finally:
        cur.close()

    for meeting_id in ids:
        respond_to_meeting(conn, meeting_id, user_id, response)
    return len(ids)


def cancel_series(conn, series_id: int, organizer_id: int, now: datetime | None = None) -> int:
    """Cancel the organizer's upcoming meetings in a series. Past meetings are left alone."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE meetings SET status = 'cancelled' "
            "WHERE series_id = %s AND organizer_id = %s "
            "AND status IN ('pending', 'confirmed') AND start_at >= %s",
            (series_id, organizer_id, now),
        )
        count = cur.rowcount
        conn.commit()
        return count
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()