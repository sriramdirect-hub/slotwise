from datetime import time, timedelta, timezone
from zoneinfo import ZoneInfo

from modules.availability import load_free_time, local_to_utc
from modules.bookings import _covers, find_user_by_email
from modules.formatting import format_clock

MAX_INVITEES = 9
HEATMAP_START = time(7, 0)
HEATMAP_END = time(21, 0)


def parse_emails(text: str) -> tuple[list[str], list[str]]:
    """Split pasted emails (commas, semicolons, spaces or new lines). Returns (valid, invalid)."""
    raw = (
        text.replace(";", ",")
        .replace("\t", ",")
        .replace("\n", ",")
        .replace(" ", ",")
        .split(",")
    )
    valid, invalid, seen = [], [], set()
    for item in raw:
        email = item.strip().lower()
        if not email or email in seen:
            continue
        seen.add(email)
        domain = email.split("@")[-1]
        if "@" in email and "." in domain and not domain.startswith(".") and not email.startswith("@"):
            valid.append(email)
        else:
            invalid.append(email)
    return valid, invalid


def resolve_people(conn, emails: list[str]):
    """Return (found users, emails with no Slotwise account)."""
    found, missing = [], []
    for email in emails:
        user = find_user_by_email(conn, email)
        if user:
            found.append(user)
        else:
            missing.append(email)
    return found, missing


def local_label(start_utc, tz_name: str, fmt: str = "12") -> str:
    """A UTC start time shown as a clock time in one timezone."""
    local = start_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    return format_clock(local.time(), fmt)


def availability_heatmap(conn, people, day, duration_minutes: int, organizer_tz: str,
                         step_minutes: int = 30) -> list[dict]:
    """
    people: (user_id, timezone) pairs, including the organizer.
    Returns one cell per possible start time in the organizer's day window.
    Each cell counts how many people are free for the whole meeting.
    """
    free_lists = [load_free_time(conn, uid, day, tz) for uid, tz in people]
    window_start, window_end = local_to_utc(day, HEATMAP_START, HEATMAP_END, organizer_tz)[0]
    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=step_minutes)
    total = len(people)

    cells = []
    cursor = window_start
    while cursor + duration <= window_end:
        end = cursor + duration
        free = sum(1 for free_ranges in free_lists if _covers(free_ranges, cursor, end))
        cells.append({
            "start": cursor,
            "end": end,
            "free": free,
            "total": total,
            "all_free": free == total,
            "level": round(4 * free / total) if total else 0,  # 0 to 4 for colour shading
        })
        cursor += step
    return cells