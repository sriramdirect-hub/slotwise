from datetime import datetime, timedelta

# All datetimes must use the same timezone. Store and compare in UTC.
Interval = tuple[datetime, datetime]


def merge_intervals(intervals: list[Interval]) -> list[Interval]:
    """Sort time ranges and join any that overlap or touch."""
    cleaned = sorted((s, e) for s, e in intervals if e > s)
    merged: list[Interval] = []
    for start, end in cleaned:
        if merged and start <= merged[-1][1]:
            prev_start, prev_end = merged[-1]
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract_intervals(free: list[Interval], busy: list[Interval]) -> list[Interval]:
    """Remove busy time from free time. Example: 9-18 minus 12-13 gives 9-12 and 13-18."""
    result: list[Interval] = []
    busy = merge_intervals(busy)
    for f_start, f_end in merge_intervals(free):
        cursor = f_start
        for b_start, b_end in busy:
            if b_end <= cursor or b_start >= f_end:
                continue
            if b_start > cursor:
                result.append((cursor, b_start))
            cursor = max(cursor, b_end)
            if cursor >= f_end:
                break
        if cursor < f_end:
            result.append((cursor, f_end))
    return result


def intersect_intervals(a: list[Interval], b: list[Interval]) -> list[Interval]:
    """Return only the time that appears in both lists."""
    a = merge_intervals(a)
    b = merge_intervals(b)
    result: list[Interval] = []
    i = j = 0
    while i < len(a) and j < len(b):
        start = max(a[i][0], b[j][0])
        end = min(a[i][1], b[j][1])
        if start < end:
            result.append((start, end))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return result


def split_into_slots(intervals: list[Interval], duration_minutes: int,
                     step_minutes: int = 30) -> list[Interval]:
    """Cut free ranges into meeting-length slots, starting every step_minutes."""
    duration = timedelta(minutes=duration_minutes)
    step = timedelta(minutes=step_minutes)
    slots: list[Interval] = []
    for start, end in intervals:
        cursor = start
        while cursor + duration <= end:
            slots.append((cursor, cursor + duration))
            cursor += step
    return slots


def find_common_slots(free_lists: list[list[Interval]], duration_minutes: int,
                      step_minutes: int = 30) -> list[Interval]:
    """
    Given each person's free time, return the slots every person can attend.
    Works for one-on-one (2 lists) and group meetings (3 or more lists).
    """
    if not free_lists:
        return []
    common = merge_intervals(free_lists[0])
    for free in free_lists[1:]:
        common = intersect_intervals(common, free)
    return split_into_slots(common, duration_minutes, step_minutes)