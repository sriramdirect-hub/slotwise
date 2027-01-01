from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def format_clock(value, fmt: str = "12") -> str:
    """Show a time as 18:00 (fmt '24') or 6:00 PM (fmt '12')."""
    if isinstance(value, timedelta):  # MySQL returns TIME columns as timedelta
        value = (datetime.min + value).time()
    if fmt == "24":
        return value.strftime("%H:%M")
    return value.strftime("%I:%M %p").lstrip("0")


def format_datetime(dt: datetime, tz_name: str, fmt: str = "12") -> str:
    """Convert a UTC datetime from the database to the user's timezone and format it."""
    local = dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    return f"{local.strftime('%d %b %Y')}, {format_clock(local.time(), fmt)}"