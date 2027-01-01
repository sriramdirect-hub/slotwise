from datetime import timezone
from zoneinfo import ZoneInfo


def _local_wall_time(dt, tz_name: str) -> str:
    """Naive local time, so the calendar shows the user's own clock time."""
    local = dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    return local.replace(tzinfo=None).isoformat()


def build_events(conn, user_id: int, tz_name: str) -> list[dict]:
    """Meetings and personal busy times in the shape FullCalendar expects."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT DISTINCT m.id, m.title, m.start_at, m.end_at, m.status FROM meetings m "
            "LEFT JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE m.status IN ('pending', 'confirmed') AND (m.organizer_id = %s OR p.user_id = %s)",
            (user_id, user_id),
        )
        meetings = cur.fetchall()
        cur.execute(
            "SELECT id, start_at, end_at, label FROM busy_blocks WHERE user_id = %s",
            (user_id,),
        )
        blocks = cur.fetchall()
    finally:
        cur.close()

    events = []
    for m in meetings:
        suffix = "" if m["status"] == "confirmed" else " (pending)"
        events.append({
            "id": f"m{m['id']}",
            "title": f"{m['title']}{suffix}",
            "start": _local_wall_time(m["start_at"], tz_name),
            "end": _local_wall_time(m["end_at"], tz_name),
            "classNames": [f"ev-{m['status']}"],
        })
    for b in blocks:
        events.append({
            "id": f"b{b['id']}",
            "title": b["label"] or "Busy",
            "start": _local_wall_time(b["start_at"], tz_name),
            "end": _local_wall_time(b["end_at"], tz_name),
            "classNames": ["ev-busy"],
        })
    return events


def get_meeting_for_user(conn, meeting_id: int, user_id: int):
    """The meeting if this user organized it or was invited, otherwise None."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT DISTINCT m.id, m.title, m.organizer_id, m.start_at, m.end_at, m.status "
            "FROM meetings m LEFT JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE m.id = %s AND (m.organizer_id = %s OR p.user_id = %s)",
            (meeting_id, user_id, user_id),
        )
        return cur.fetchone()
    finally:
        cur.close()