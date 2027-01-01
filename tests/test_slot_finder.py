from datetime import datetime

from modules.slot_finder import (
    find_common_slots,
    intersect_intervals,
    merge_intervals,
    subtract_intervals,
)

DAY = datetime(2027, 1, 4)  # a Monday


def t(hour, minute=0):
    return DAY.replace(hour=hour, minute=minute)


def test_merge_overlapping_ranges():
    assert merge_intervals([(t(9), t(11)), (t(10), t(12))]) == [(t(9), t(12))]


def test_subtract_busy_block_in_middle():
    assert subtract_intervals([(t(9), t(18))], [(t(12), t(13))]) == [
        (t(9), t(12)),
        (t(13), t(18)),
    ]


def test_subtract_busy_block_outside_range_changes_nothing():
    assert subtract_intervals([(t(9), t(10))], [(t(12), t(13))]) == [(t(9), t(10))]


def test_intersect_two_ranges():
    assert intersect_intervals([(t(9), t(12))], [(t(11), t(15))]) == [(t(11), t(12))]


def test_two_people_common_slots():
    a = [(t(9), t(12))]
    b = [(t(10), t(11, 30))]
    slots = find_common_slots([a, b], duration_minutes=30)
    assert [start for start, _ in slots] == [t(10), t(10, 30), t(11)]


def test_group_of_three_common_slots():
    a = [(t(9), t(12))]
    b = [(t(10), t(11, 30))]
    c = [(t(10, 30), t(12))]
    slots = find_common_slots([a, b, c], duration_minutes=30)
    assert [start for start, _ in slots] == [t(10, 30), t(11)]


def test_no_common_time_returns_empty():
    a = [(t(9), t(10))]
    b = [(t(14), t(15))]
    assert find_common_slots([a, b], duration_minutes=30) == []


def test_meeting_longer_than_overlap_returns_empty():
    a = [(t(10), t(10, 45))]
    b = [(t(10), t(11))]
    assert find_common_slots([a, b], duration_minutes=60) == []