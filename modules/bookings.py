from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from modules.availability import load_free_time

VALID_RESPONSES = {"accepted", "declined", "proposed_new_time"}


def compute_status(responses: list[str]) -> str:
    """Decide the meeting status from the invitees' responses."""
    if any(r == "declined" for r in responses):
        return "cancelled"
    if responses and all(r == "accepted" for r in responses):
        return "confirmed"
    return "pending"


def _covers(free_ranges, start, end) -> bool:
    """True if one free range fully contains the meeting."""
    return any(s <= start and end <= e for s, e in free_ranges)


def create_meeting(conn, organizer_id: int, title: str, duration_minutes: int,
                   start_utc: datetime, people: list[tuple[int, str]]) -> int:
    """
    people: (user_id, timezone) for everyone, including the organizer.
    Saves a pending meeting only if every person is free at that time.
    """
    end_utc = start_utc + timedelta(minutes=duration_minutes)
    utc_start = start_utc.replace(tzinfo=timezone.utc)

    for user_id, tz in people:
        # Check the day in this user's own timezone
        local_day = utc_start.astimezone(ZoneInfo(tz)).date()
        free = load_free_time(conn, user_id, local_day, tz)
        if not _covers(free, start_utc, end_utc):
            raise ValueError(f"User {user_id} is not free at that time")

    cur = conn.cursor()
    try:
        cur.execute(
            "INSERT INTO meetings (organizer_id, title, duration_minutes, start_at, end_at, status) "
            "VALUES (%s, %s, %s, %s, %s, 'pending')",
            (organizer_id, title, duration_minutes, start_utc, end_utc),
        )
        meeting_id = cur.lastrowid

        for user_id, _tz in people:
            response = "accepted" if user_id == organizer_id else "invited"
            cur.execute(
                "INSERT INTO meeting_participants (meeting_id, user_id, response) VALUES (%s, %s, %s)",
                (meeting_id, user_id, response),
            )
        conn.commit()
        return meeting_id
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def respond_to_meeting(conn, meeting_id: int, user_id: int, response: str,
                       proposed_start=None, proposed_end=None) -> str:
    """An invitee accepts, declines, or proposes a new time. Returns the new meeting status."""
    if response not in VALID_RESPONSES:
        raise ValueError("Response must be accepted, declined, or proposed_new_time")
    if response == "proposed_new_time" and not (proposed_start and proposed_end):
        raise ValueError("A proposed time needs a start and an end")

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "UPDATE meeting_participants SET response = %s, proposed_start_at = %s, proposed_end_at = %s "
            "WHERE meeting_id = %s AND user_id = %s",
            (response, proposed_start, proposed_end, meeting_id, user_id),
        )

        cur.execute(
            "SELECT p.response FROM meeting_participants p "
            "JOIN meetings m ON m.id = p.meeting_id "
            "WHERE p.meeting_id = %s AND p.user_id <> m.organizer_id",
            (meeting_id,),
        )
        responses = [row["response"] for row in cur.fetchall()]
        status = compute_status(responses)

        cur.execute("UPDATE meetings SET status = %s WHERE id = %s", (status, meeting_id))
        conn.commit()
        return status
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def find_user_by_email(conn, email: str):
    """Return the user with this email, or None."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT id, full_name, email, timezone FROM users WHERE email = %s",
            (email.lower(),),
        )
        return cur.fetchone()
    finally:
        cur.close()


def get_invite(conn, meeting_id: int, user_id: int):
    """
    The meeting if this user can still reply to it, otherwise None.
    A user can reply while their response is 'invited' or while their own
    proposed time is waiting for the organizer.
    """
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT m.id, m.title, m.organizer_id, m.start_at, p.response "
            "FROM meetings m "
            "JOIN meeting_participants p ON p.meeting_id = m.id "
            "WHERE m.id = %s AND p.user_id = %s "
            "AND p.response IN ('invited', 'proposed_new_time') "
            "AND m.status = 'pending'",
            (meeting_id, user_id),
        )
        return cur.fetchone()
    finally:
        cur.close()


def pending_invites(conn, user_id: int) -> list[dict]:
    """Meeting requests this user has not finished answering."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT m.id, m.title, m.start_at, m.end_at, p.response, "
            "u.full_name AS organizer_name "
            "FROM meeting_participants p "
            "JOIN meetings m ON m.id = p.meeting_id "
            "JOIN users u ON u.id = m.organizer_id "
            "WHERE p.user_id = %s "
            "AND p.response IN ('invited', 'proposed_new_time') "
            "AND m.status = 'pending' "
            "ORDER BY m.start_at",
            (user_id,),
        )
        return cur.fetchall()
    finally:
        cur.close()


# ---------- Propose a new time ----------

def _timezone_of(conn, user_id: int) -> str:
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT timezone FROM users WHERE id = %s", (user_id,))
        return cur.fetchone()["timezone"]
    finally:
        cur.close()


def propose_new_time(conn, meeting_id: int, user_id: int, start_local_text: str, tz_name: str):
    """
    The invitee suggests a different start time. Everyone in the meeting must be free at that time.
    A new suggestion replaces any earlier one from the same invitee.
    """
    if not get_invite(conn, meeting_id, user_id):
        raise ValueError("This request can no longer be changed")

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT organizer_id, duration_minutes, start_at, end_at FROM meetings WHERE id = %s",
            (meeting_id,),
        )
        meeting = cur.fetchone()
        cur.execute(
            "SELECT user_id FROM meeting_participants WHERE meeting_id = %s",
            (meeting_id,),
        )
        everyone = [row["user_id"] for row in cur.fetchall()]
    finally:
        cur.close()

    try:
        local = datetime.strptime(start_local_text, "%Y-%m-%dT%H:%M").replace(tzinfo=ZoneInfo(tz_name))
    except ValueError:
        raise ValueError("Choose a valid date and time")

    start_utc = local.astimezone(timezone.utc).replace(tzinfo=None)
    end_utc = start_utc + timedelta(minutes=meeting["duration_minutes"])

    if start_utc <= datetime.now(timezone.utc).replace(tzinfo=None):
        raise ValueError("That time has already passed")
    if start_utc < meeting["end_at"] and end_utc > meeting["start_at"]:
        raise ValueError("Pick a time that doesn't overlap the original time")

    for person_id in everyone:
        person_tz = _timezone_of(conn, person_id)
        local_day = start_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(person_tz)).date()
        free = load_free_time(conn, person_id, local_day, person_tz)
        if not _covers(free, start_utc, end_utc):
            raise ValueError("That time doesn't work for everyone. Try another time.")

    cur = conn.cursor()
    try:
        cur.execute(
            "UPDATE meeting_participants SET response = 'proposed_new_time', "
            "proposed_start_at = %s, proposed_end_at = %s WHERE meeting_id = %s AND user_id = %s",
            (start_utc, end_utc, meeting_id, user_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()

    return start_utc, end_utc


def proposals_for_organizer(conn, organizer_id: int) -> list[dict]:
    """New times that invitees have suggested for the organizer's meetings."""
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT m.id, m.title, m.start_at AS original_start, "
            "p.proposed_start_at, p.proposed_end_at, u.id AS invitee_id, u.full_name AS invitee_name "
            "FROM meetings m "
            "JOIN meeting_participants p ON p.meeting_id = m.id "
            "JOIN users u ON u.id = p.user_id "
            "WHERE m.organizer_id = %s AND m.status = 'pending' AND p.response = 'proposed_new_time' "
            "ORDER BY p.proposed_start_at",
            (organizer_id,),
        )
        return cur.fetchall()
    finally:
        cur.close()


def decide_proposal(conn, meeting_id: int, organizer_id: int, decision: str) -> dict:
    """The organizer accepts the suggested time, or declines it so the invitee can reply again."""
    if decision not in ("accept", "decline"):
        raise ValueError("Invalid choice")

    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(
            "SELECT p.user_id AS invitee_id, p.proposed_start_at, p.proposed_end_at, "
            "m.title, m.start_at AS original_start "
            "FROM meeting_participants p JOIN meetings m ON m.id = p.meeting_id "
            "WHERE p.meeting_id = %s AND m.organizer_id = %s "
            "AND p.response = 'proposed_new_time' AND m.status = 'pending'",
            (meeting_id, organizer_id),
        )
        row = cur.fetchone()
    finally:
        cur.close()

    if not row:
        raise ValueError("This proposal is no longer available")

    invitee_id = row["invitee_id"]
    cur = conn.cursor()
    try:
        if decision == "accept":
            cur.execute(
                "UPDATE meetings SET start_at = %s, end_at = %s WHERE id = %s",
                (row["proposed_start_at"], row["proposed_end_at"], meeting_id),
            )
            cur.execute(
                "UPDATE meeting_participants SET response = 'accepted', "
                "proposed_start_at = NULL, proposed_end_at = NULL WHERE meeting_id = %s AND user_id = %s",
                (meeting_id, invitee_id),
            )
            cur.execute(
                "SELECT response FROM meeting_participants WHERE meeting_id = %s AND user_id <> %s",
                (meeting_id, organizer_id),
            )
            status = compute_status([r[0] for r in cur.fetchall()])
        else:
            cur.execute(
                "UPDATE meeting_participants SET response = 'invited', "
                "proposed_start_at = NULL, proposed_end_at = NULL WHERE meeting_id = %s AND user_id = %s",
                (meeting_id, invitee_id),
            )
            status = "pending"

        cur.execute("UPDATE meetings SET status = %s WHERE id = %s", (status, meeting_id))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()

    return {
        "invitee_id": invitee_id,
        "title": row["title"],
        "start": row["proposed_start_at"],
        "original_start": row["original_start"],
        "status": status,
    }