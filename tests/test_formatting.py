from datetime import datetime, time, timedelta

from modules.formatting import format_clock, format_datetime


def test_24_hour_clock():
    assert format_clock(time(18, 0), "24") == "18:00"


def test_12_hour_clock_evening():
    assert format_clock(time(18, 0), "12") == "6:00 PM"


def test_12_hour_clock_morning_has_no_leading_zero():
    assert format_clock(time(9, 5), "12") == "9:05 AM"


def test_mysql_timedelta_value_is_formatted():
    assert format_clock(timedelta(hours=9, minutes=30), "24") == "09:30"


def test_utc_datetime_shown_in_local_12_hour_time():
    # 04:30 UTC is 10:00 AM in Kolkata
    assert format_datetime(datetime(2027, 1, 4, 4, 30), "Asia/Kolkata", "12") == "04 Jan 2027, 10:00 AM"