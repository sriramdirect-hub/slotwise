from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CORE_START_HOUR = 10          # local time, 10:00 or later
CORE_END_MINUTE = 17 * 60     # local time, finishes by 17:00
BUFFER = timedelta(minutes=15)


def _local(dt_utc: datetime, tz_name: str) -> datetime:
    return dt_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))


def _in_core_hours(start_utc: datetime, end_utc: datetime, tz_name: str) -> bool:
    start = _local(start_utc, tz_name)
    end = _local(end_utc, tz_name)
    return (
        start.date() == end.date()
        and start.hour >= CORE_START_HOUR
        and end.hour * 60 + end.minute <= CORE_END_MINUTE
    )


def _gap_to_nearest_commitment(start: datetime, end: datetime, busy) -> timedelta | None:
    gaps = []
    for b_start, b_end in busy:
        if b_end <= start:
            gaps.append(start - b_end)
        elif b_start >= end:
            gaps.append(b_start - end)
    return min(gaps) if gaps else None


def rank_slots(slots, timezones: list[str], busy_per_person) -> list[dict]:
    """
    Score each common slot from 0 to 100 and explain the score in plain words.
    slots: (start_utc, end_utc) pairs that are already free for everyone.
    timezones: each person's timezone name.
    busy_per_person: each person's busy intervals in UTC.
    """
    ranked = []
    for start, end in slots:
        score = 50
        reasons = []

        if all(_in_core_hours(start, end, tz) for tz in timezones):
            score += 25
            reasons.append("Inside core hours for everyone")

        tight = False
        for busy in busy_per_person:
            gap = _gap_to_nearest_commitment(start, end, busy)
            if gap is not None and gap < BUFFER:
                tight = True

        if tight:
            score -= 15
            reasons.append("Close to another commitment")
        else:
            score += 15
            reasons.append("Clear time before and after")

        ranked.append({
            "start": start,
            "end": end,
            "score": max(0, min(100, score)),
            "reasons": reasons,
            "best": False,
        })

    ranked.sort(key=lambda r: (-r["score"], r["start"]))
    if ranked:
        ranked[0]["best"] = True
    return ranked