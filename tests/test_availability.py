from datetime import date, datetime, time

from modules.availability import free_intervals, working_intervals
from modules.slot_finder import find_common_slots

MONDAY = date(2027, 1, 4)
IST = "Asia/Kolkata"       # UTC+5:30
NY = "America/New_York"    # UTC-5 in January

RULES = [{"weekday": 0, "start_time": time(9), "end_time": time(18)}]  # Monday 9-18


def utc(hour, minute=0):
    return datetime(MONDAY.year, MONDAY.month, MONDAY.day, hour, minute)


def test_weekly_rule_converted_to_utc():
    # 9:00 IST = 03:30 UTC, 18:00 IST = 12:30 UTC
    assert working_intervals(MONDAY, RULES, [], IST) == [(utc(3, 30), utc(12, 30))]


def test_unavailable_override_removes_the_day():
    overrides = [{"override_date": MONDAY, "is_available": 0, "start_time": None, "end_time": None}]
    assert working_intervals(MONDAY, RULES, overrides, IST) == []


def test_custom_hours_override_replaces_weekly_rule():
    # 10:00-12:00 IST = 04:30-06:30 UTC
    overrides = [{"override_date": MONDAY, "is_available": 1,
                  "start_time": time(10), "end_time": time(12)}]
    assert working_intervals(MONDAY, RULES, overrides, IST) == [(utc(4, 30), utc(6, 30))]


def test_busy_block_is_removed_from_working_hours():
    busy = [(utc(6), utc(7))]
    assert free_intervals(MONDAY, RULES, [], busy, IST) == [
        (utc(3, 30), utc(6)),
        (utc(7), utc(12, 30)),
    ]


def test_people_in_different_timezones_can_have_no_common_time():
    # Kolkata 9-18 = 03:30-12:30 UTC, New York 9-18 = 14:00-23:00 UTC
    a = working_intervals(MONDAY, RULES, [], IST)
    b = working_intervals(MONDAY, RULES, [], NY)
    assert find_common_slots([a, b], duration_minutes=30) == []