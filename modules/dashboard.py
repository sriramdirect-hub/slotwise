from datetime import datetime, timezone


def categorize_meetings(meetings: list[dict], now: datetime) -> dict[str, list[dict]]:
    """Sort meetings into pending, upcoming, past, and cancelled groups."""
    result = {"pending": [], "upcoming": [], "past": [], "cancelled": []}
    for m in sorted(meetings, key=lambda m: m["start_at"]):
        if m["status"] == "cancelled":
            result["cancelled"].append(m)
        elif m["status"] == "pending":
            result["pending"].append(m)
        elif m["start_at"] >= now:
            result["upcoming"].append(m)
        else:
            result["past"].append(m)
    return result


def get_user_meetings(conn, user_id: int) -> list[dict]:
    """Every meeting this user organized or was invited to."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT DISTINCT m.id, m.title, m.start_at, m.end_at, m.status, m.organizer_id "
            "FROM meetings m "
            "JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE p.user_id = %s "
            "ORDER BY m.start_at",
            (user_id,),
        )
        return cur.fetchall()
    finally:
        cur.close()


def dashboard(conn, user_id: int, now: datetime | None = None) -> dict[str, list[dict]]:
    """Return one user's meetings grouped by status. Times are UTC, as stored in the database."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    return categorize_meetings(get_user_meetings(conn, user_id), now)