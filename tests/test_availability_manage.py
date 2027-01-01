import pytest

from modules.availability import add_busy_block, add_rule


def test_working_hours_end_before_start_is_rejected():
    # Validation happens before any database call, so no connection is needed
    with pytest.raises(ValueError):
        add_rule(None, 1, 0, "18:00", "09:00")


def test_busy_block_end_before_start_is_rejected():
    with pytest.raises(ValueError):
        add_busy_block(None, 1, "2027-01-04T12:00", "2027-01-04T10:00", "Doctor", "Asia/Kolkata")