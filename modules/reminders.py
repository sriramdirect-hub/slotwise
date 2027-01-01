from datetime import datetime, timedelta, timezone

from modules.formatting import format_datetime
from modules.notifications import APP_BASE_URL, _build, get_user_contact, send_email
from modules.recurring import cancel_series

ONE_HOUR = timedelta(hours=1)
ONE_DAY = timedelta(hours=24)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def reminder_kind(start_utc: datetime, now_utc: datetime) -> str | None:
    """'1h' within the hour before a meeting, '24h' within the day before, otherwise None."""
    if start_utc <= now_utc or start_utc > now_utc + ONE_DAY:
        return None
    if start_utc <= now_utc + ONE_HOUR:
        return "1h"
    return "24h"


DUE_SQL = (
    "SELECT m.id AS meeting_id, m.title, m.start_at, p.user_id, "
    "u.email, u.timezone, u.time_format, o.full_name AS organizer_name "
    "FROM meetings m "
    "JOIN meeting_participants p ON p.meeting_id = m.id AND p.response = 'accepted' "
    "JOIN users u ON u.id = p.user_id "
    "JOIN users o ON o.id = m.organizer_id "
    "WHERE m.status = 'confirmed' AND m.start_at > %s AND m.start_at <= %s"
)


def _due_rows(conn, now: datetime) -> list[dict]:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(DUE_SQL, (now, now + ONE_DAY))
        return cur.fetchall()
    finally:
        cur.close()


def _claim(conn, meeting_id: int, user_id: int, kind: str) -> bool:
    """Record that a reminder is being sent. Returns False if it was already sent."""
    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT IGNORE INTO reminder_log (meeting_id, user_id, kind) VALUES (%s, %s, %s)",
            (meeting_id, user_id, kind),
        )
        conn.commit()
        return cur.rowcount == 1
    finally:
        cur.close()


def _release(conn, meeting_id: int, user_id: int, kind: str) -> None:
    """Undo a claim when the email fails, so the next run tries again."""
    cur = conn.cursor()
    try:
        cur.execute(
            "DELETE FROM reminder_log WHERE meeting_id = %s AND user_id = %s AND kind = %s",
            (meeting_id, user_id, kind),
        )
        conn.commit()
    finally:
        cur.close()


def _reminder_message(row: dict, when: str, kind: str):
    if kind == "1h":
        heading = "Your meeting starts in one hour"
    else:
        heading = "Reminder: a meeting within the next 24 hours"
    return _build(
        row["email"],
        f"Reminder: {row['title']}",
        heading,
        f"{row['title']} is coming up",
        [
            f"Meeting: {row['title']}",
            f"When: {when}",
            f"With: {row['organizer_name']}",
        ],
        "Open dashboard",
        f"{APP_BASE_URL}/dashboard",
    )


def send_due_reminders(conn, now: datetime | None = None, sender=None) -> int:
    """Send every reminder that is due and not yet sent. Returns how many were sent."""
    now = now or _utc_now()
    sender = sender or send_email
    sent = 0
    for row in _due_rows(conn, now):
        kind = reminder_kind(row["start_at"], now)
        if kind is None or not _claim(conn, row["meeting_id"], row["user_id"], kind):
            continue
        try:
            when = format_datetime(row["start_at"], row["timezone"], row["time_format"])
            sender(_reminder_message(row, when, kind))
            sent += 1
        except Exception:
            _release(conn, row["meeting_id"], row["user_id"], kind)
    return sent


def _participants_except(conn, meeting_id: int, organizer_id: int) -> list[dict]:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT u.email, u.timezone, u.time_format "
            "FROM meeting_participants p JOIN users u ON u.id = p.user_id "
            "WHERE p.meeting_id = %s AND p.user_id <> %s",
            (meeting_id, organizer_id),
        )
        return cur.fetchall()
    finally:
        cur.close()


def _cancel_message(title: str, organizer_name: str, when: str, email: str):
    return _build(
        email,
        f"Cancelled: {title}",
        "Meeting cancelled",
        f"{title} has been cancelled",
        [
            f"Meeting: {title}",
            f"Was scheduled for: {when}",
            f"Organised by: {organizer_name}",
            "It has been removed from your Slotwise calendar.",
        ],
        "Open dashboard",
        f"{APP_BASE_URL}/dashboard",
    )


def cancel_and_notify(conn, series_id: int, organizer_id: int, sender=None,
                      now: datetime | None = None) -> int:
    """Cancel a series' upcoming meetings and email every invitee. Returns how many were cancelled."""
    now = now or _utc_now()
    sender = sender or send_email

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, title, start_at FROM meetings "
            "WHERE series_id = %s AND organizer_id = %s "
            "AND status IN ('pending', 'confirmed') AND start_at >= %s",
            (series_id, organizer_id, now),
        )
        upcoming = cur.fetchall()
    finally:
        cur.close()

    count = cancel_series(conn, series_id, organizer_id, now)
    if not count:
        return 0

    organizer_name = get_user_contact(conn, organizer_id)["full_name"]
    for meeting in upcoming:
        for person in _participants_except(conn, meeting["id"], organizer_id):
            when = format_datetime(meeting["start_at"], person["timezone"], person["time_format"])
            try:
                sender(_cancel_message(meeting["title"], organizer_name, when, person["email"]))
            except Exception:
                pass  # the cancellation still applies if one email fails
    return count