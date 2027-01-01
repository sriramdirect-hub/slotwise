from datetime import datetime, timezone

PRODID = "-//Slotwise//Scheduling//EN"


def _escape(text: str) -> str:
    """Escape characters that have a special meaning in calendar files."""
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%SZ")


def _fold(line: str) -> str:
    """Lines over 75 characters must wrap. Continuation lines start with a space."""
    if len(line) <= 75:
        return line
    chunks = [line[:75]]
    rest = line[75:]
    while rest:
        chunks.append(" " + rest[:74])
        rest = rest[74:]
    return "\r\n".join(chunks)


def build_ics(meeting_id: int, title: str, start_utc: datetime, end_utc: datetime,
              organizer_name: str, host: str = "slotwise.local") -> str:
    """A single-event calendar file. Times are UTC, which every calendar app understands."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:slotwise-{meeting_id}@{host}",
        f"DTSTAMP:{_stamp(now)}",
        f"DTSTART:{_stamp(start_utc)}",
        f"DTEND:{_stamp(end_utc)}",
        f"SUMMARY:{_escape(title)}",
        f"DESCRIPTION:{_escape('Booked with Slotwise by ' + organizer_name)}",
        "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"