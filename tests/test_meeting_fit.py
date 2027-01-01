from datetime import datetime

from modules.bookings import _covers


def t(hour, minute=0):
    return datetime(2027, 1, 4, hour, minute)


def test_meeting_inside_free_range_fits():
    assert _covers([(t(9), t(12))], t(10), t(10, 30)) is True


def test_meeting_running_past_free_range_does_not_fit():
    assert _covers([(t(9), t(12))], t(11, 45), t(12, 15)) is False